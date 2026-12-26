"""Routing, reading and receipts for the pinned agents and skills (offline, hermetic)."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class Routing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        archive = ROOT / "dist/neqsim.zip"
        if archive.exists():
            with ZipFile(archive) as bundle:
                bundle.extractall(temp.name)
            cls.skill = Path(temp.name) / "skills/neqsim"
        else:
            cls.skill = ROOT / "plugins/neqsim/skills/neqsim"
        cls.scripts = cls.skill / "scripts"
        cls.work = Path(temp.name) / "work"
        cls.work.mkdir()

    def run_script(self, name, *args, env=None, check=True):
        environment = {**os.environ, "NEQSIM_OFFLINE": "1"}
        environment.pop("NEQSIM_PUBLIC_PACKS", None)
        environment.update(env or {})
        return subprocess.run(
            [sys.executable, "-I", "-S", str(self.scripts / name), *args],
            text=True,
            capture_output=True,
            check=check,
            cwd=self.work,
            env=environment,
        )

    def test_characterization_prompt_routes_to_the_specialist(self):
        result = self.run_script(
            "route.py",
            "do fluid characterization and PVT simulation for the reservoir wet gas",
            "--json",
            "--no-receipt",
        )
        route = json.loads(result.stdout)
        ids = [item["id"] for item in route["workflows"] if item["role"] == "selected"]
        self.assertEqual(route["route"], "study plan")
        self.assertEqual(ids, ["pvt-agent", "fluid-characterization-agent"])
        skills = {
            skill["id"]
            for item in route["workflows"]
            for skill in item["required_skills"]
        }
        self.assertIn("neqsim-pvt-regression-characterization-factor", skills)
        self.assertIn("neqsim-fluid-quality-check", skills)

    def test_unmatched_intent_gives_candidates_and_a_receipt(self):
        receipt = self.work / "candidates.json"
        result = self.run_script(
            "route.py",
            "design a heat exchanger network for waste heat recovery",
            "--receipt",
            str(receipt),
        )
        self.assertIn("catalog search", result.stdout)
        data = json.loads(receipt.read_text())
        roles = [item["role"] for item in data["workflows"]]
        self.assertEqual(data["route"], "catalog search")
        self.assertIn("selected", roles)
        self.assertIn("candidate", roles)
        self.assertTrue(all(item["read"] is False for item in data["workflows"]))

    def test_study_plan_lists_the_catalog_matches_too(self):
        request = "Size a relief valve for a fire case on a separator"
        receipt = self.work / "relief.json"
        result = self.run_script("route.py", request, "--receipt", str(receipt))
        roles = {item["id"]: item["role"] for item in json.loads(receipt.read_text())["workflows"]}
        self.assertEqual(roles["process-engineer-agent"], "selected")
        self.assertEqual(roles["neqsim-psv-orifice-screening"], "selected")
        self.assertEqual(roles["neqsim-relief-load-screening"], "candidate")
        self.assertIn("--read neqsim-psv-orifice-screening", result.stdout)
        self.assertNotIn("--read neqsim-relief-load-screening", result.stdout)
        self.assertNotIn("No good match", result.stdout)

    def test_poor_match_is_reported(self):
        request = "How accurate is my gas metering station"
        self.assertIn("No good match", self.run_script("route.py", request, "--no-receipt").stdout)
        output = json.loads(self.run_script("route.py", request, "--json", "--no-receipt").stdout)
        self.assertFalse(output["good_match"])

    def test_request_without_a_match_fails(self):
        result = self.run_script("route.py", "zzzzqq xxyyzz", "--no-receipt", check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("No pinned workflow matches", result.stderr)

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_offline_public_pack(self):
        archive = ROOT / "dist/neqsim-public-packs.zip"
        unpacked = self.work / "public"
        with ZipFile(archive) as bundle:
            bundle.extractall(unpacked)
        for root in (archive, unpacked):
            with self.subTest(root=root.name):
                receipt = self.work / "flash.json"
                self.run_script("route.py", "Flash methane and water", "--receipt", str(receipt))
                for kind, name, member in (
                    ("skill", "neqsim-fluid-quality-check", "skills/neqsim-fluid-quality-check/SKILL.md"),
                    ("agent", "pvt-agent", "agents/pvt-agent.md"),
                ):
                    path = "neqsim-community/" + member
                    result = self.run_script(
                        "catalog.py", "--read", name, "--kind", kind, "--source", "community",
                        "--receipt", str(receipt), env={"NEQSIM_PUBLIC_PACKS": str(root)},
                    )
                    expected = (unpacked / path).read_text(encoding="utf-8")
                    self.assertEqual(result.stdout, expected if expected.endswith("\n") else expected + "\n")
                    rows = json.loads(receipt.read_text())["workflows"]
                    item = next(row for row in rows if row["id"] == name)
                    self.assertEqual(item["read_from"], "public pack " + path)
                    self.assertEqual(item["sha256"], hashlib.sha256(expected.encode()).hexdigest())
                    self.assertTrue(item["read"])
                    self.assertNotIn(str(self.work), result.stderr)

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_public_pack_rejects_substitution(self):
        root = self.work / "changed"
        archive = ROOT / "dist/neqsim-public-packs.zip"
        member = "neqsim-community/agents/pvt-agent.md"
        receipt = self.work / "unchanged.json"
        self.run_script("route.py", "Flash methane and water", "--receipt", str(receipt))
        before = receipt.read_bytes()
        # An explicit pack must never fall through to another source.
        checkout = self.work / "alternate/neqsim-community-agents/agents/pvt-agent"
        checkout.mkdir(parents=True)
        (checkout / "AGENT.md").write_text("unverified alternate")

        def reject(path):
            result = self.run_script(
                "catalog.py", "--read", "pvt-agent", "--kind", "agent", "--source", "community",
                "--receipt", str(receipt), check=False,
                env={"NEQSIM_PUBLIC_PACKS": str(path), "NEQSIM_WORKFLOW_ROOTS": str(self.work / "alternate")},
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("public pack", result.stderr)
            self.assertEqual(receipt.read_bytes(), before)

        reject(root)
        with ZipFile(archive) as bundle:
            bundle.extractall(root)
        target = root / member
        original = target.read_bytes()
        target.write_bytes(b"X" + original[1:])
        reject(root)
        target.write_bytes(original)
        (root / "sources.json").write_text("{}")
        reject(root)
        damaged = self.work / "bad.zip"
        damaged.write_bytes(b"not a ZIP")
        reject(damaged)
        with ZipFile(archive) as source, ZipFile(damaged, "w") as output:
            for name in ("sources.json", "neqsim-community/plugin.json", member):
                output.writestr(name, source.read(name))
            with self.assertWarns(UserWarning):
                output.writestr(member, original)
        reject(damaged)

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_identical_ids_stay_with_their_owners(self):
        name = "neqsim-compressor-antisurge-recycle"
        archive = ROOT / "dist/neqsim-public-packs.zip"
        for source, owner in (("core", "neqsim"), ("community", "neqsim-community")):
            result = self.run_script(
                "catalog.py", "--read", name, "--kind", "skill", "--source", source,
                env={"NEQSIM_PUBLIC_PACKS": str(archive)},
            )
            member = f"{owner}/skills/{name}/SKILL.md"
            self.assertIn("public pack " + member, result.stderr)
            with ZipFile(archive) as bundle:
                self.assertEqual(result.stdout.rstrip(), bundle.read(member).decode().rstrip())

    def follow_plan(self, request, *args):
        plan = self.run_script("route.py", request, *args)
        commands = [shlex.split(line)[2:] for line in plan.stdout.splitlines()
                    if line.startswith("  python scripts/catalog.py ")]
        self.assertTrue(commands)
        for command in commands:
            self.run_script("catalog.py", *command, env={
                "NEQSIM_PUBLIC_PACKS": str(ROOT / "dist/neqsim-public-packs.zip"),
            })

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_printed_commands_preserve_receipt_scope(self):
        request = "Flash methane and water"
        default = self.work / "workflow_receipt.json"
        self.addCleanup(default.unlink, missing_ok=True)
        self.run_script("route.py", "natural gas phase envelope")
        original = default.read_bytes()
        receipt = self.work / "team's case 01.json"
        self.follow_plan(request, "--receipt", receipt.name)
        self.follow_plan(request, "--no-receipt")
        self.assertEqual(default.read_bytes(), original)
        before = receipt.read_bytes()
        result = self.run_script("route.py", request, "--check-receipt", receipt.name)
        self.assertEqual(json.loads(result.stdout), {
            "route": "study plan", "matched_pack_reads": 2, "executed": False,
        })
        self.assertEqual(receipt.read_bytes(), before)

    def test_read_rejects_mixed_or_duplicate_sources_before_output(self):
        receipt = self.work / "stale.json"
        self.run_script("route.py", "Flash methane and water", "--receipt", receipt.name)
        original = receipt.read_text()
        for field, value in (("revision", "a" * 40), ("url", "old"), ("path", "old"),
                             ("duplicate", None), ("invalid", None)):
            with self.subTest(field=field):
                data = json.loads(original)
                rows = data["workflows"]
                if field == "duplicate":
                    rows.append(rows[0])
                elif field == "invalid":
                    rows.append(None)
                else:
                    rows[1][field] = value  # stale prerequisite, current agent
                receipt.write_text(json.dumps(data))
                before = receipt.read_bytes()
                result = self.run_script(
                    "catalog.py", "--read", "pvt-agent", "--kind", "agent", "--source",
                    "community", "--receipt", receipt.name, check=False,
                    env={"NEQSIM_PUBLIC_PACKS": "absent.zip"},
                )
                self.assertEqual(result.returncode, 2)
                self.assertRegex(result.stderr, "pinned catalog|workflow")
                self.assertNotIn("public pack ZIP", result.stderr)
                self.assertFalse(result.stdout)
                self.assertEqual(receipt.read_bytes(), before)

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_check_rejects_incomplete_or_changed_evidence(self):
        receipt = self.work / "transfer.json"
        request = "Flash methane and water"
        self.follow_plan(request, "--receipt", receipt.name)
        original = receipt.read_text()
        for field, value in (("sha256", "0" * 64), ("read", 1), ("read", False),
                             ("read_from", "cache"), ("role", "candidate"),
                             ("missing", None), ("request", "Different request")):
            with self.subTest(field=field):
                data = json.loads(original)
                if field == "missing":
                    data["workflows"].pop()
                elif field == "request":
                    data[field] = value
                else:
                    data["workflows"][1][field] = value
                receipt.write_text(json.dumps(data))
                before = receipt.read_bytes()
                result = self.run_script("route.py", request, "--check-receipt", receipt.name, check=False)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertEqual(receipt.read_bytes(), before)

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_unread_alternatives_are_optional(self):
        request = "design a heat exchanger network for waste heat recovery"
        self.follow_plan(request, "--receipt", "search.json")
        result = self.run_script("route.py", request, "--check-receipt", "search.json")
        self.assertEqual(json.loads(result.stdout)["route"], "catalog search")

    @unittest.skipUnless((ROOT / "dist/neqsim-public-packs.zip").exists(), "build both ZIPs first")
    def test_envelope_includes_the_extra_core_skill(self):
        request = "report the natural gas phase envelope"
        self.follow_plan(request, "--receipt", "envelope.json")
        receipt = self.work / "envelope.json"
        self.assertEqual(
            {(w["repo"], w["id"]) for w in json.loads(receipt.read_text())["workflows"] if w["read"]},
            {("neqsim", "neqsim-phase-envelope"), ("neqsim-community-agents", "pvt-agent"),
             ("neqsim-community-skills", "neqsim-fluid-quality-check")},
        )
        self.run_script("route.py", request, "--check-receipt", receipt.name)

    def test_specialist_scope_and_combined_studies(self):
        def agents(request):
            result = self.run_script("route.py", request, "--json", "--no-receipt")
            return [row["id"] for row in json.loads(result.stdout)["workflows"]
                    if row["role"] == "selected"]

        self.assertIn("ccs-transport-agent", agents("Screen the pipeline for dense CO₂ transport"))
        self.assertNotIn("ccs-transport-agent", agents("Flash pipeline gas with trace CO2"))
        self.assertNotIn("teg-dehydration-agent", agents("Flash methane with trace TEG"))
        self.assertEqual(agents("Flash methane and water"), ["pvt-agent"])
        self.assertNotIn("artificial-lift-agent", agents("check well composition and phase fractions"))
        self.assertIn("production-optimization-agent", agents("Optimize the flow assurance screening case"))
        self.assertEqual(agents("Characterize this oil sample before gas lift"),
                         ["pvt-agent", "fluid-characterization-agent"])

    def test_missing_planned_skill_stops_routing(self):
        import shutil

        copy = self.work / "incomplete"
        shutil.copytree(self.skill, copy)
        refs = copy / "references"
        catalog = refs / "catalog.tsv"
        lines = catalog.read_text().splitlines(keepends=True)
        catalog.write_text("".join(line for line in lines
                                   if not line.startswith("skill\tneqsim-phase-envelope\tneqsim\t")))
        result = self.run_script(copy / "scripts/route.py", "natural gas phase envelope",
                                 "--receipt", "missing-skill.json", check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Missing skill", result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse((self.work / "missing-skill.json").exists())

    def test_read_from_local_checkout_marks_the_receipt(self):
        roots = self.work / "roots"
        target = roots / "neqsim-community-agents/agents/pvt-agent/AGENT.md"
        target.parent.mkdir(parents=True)
        text = "test agent text\n"
        target.write_text(text)
        receipt = self.work / "read.json"
        self.run_script("route.py", "natural gas phase envelope", "--receipt", str(receipt))
        result = self.run_script(
            "catalog.py", "--read", "pvt-agent", "--kind", "agent", "--source",
            "community", "--receipt", str(receipt),
            env={"NEQSIM_WORKFLOW_ROOTS": str(roots)},
        )
        self.assertEqual(result.stdout, text)
        self.assertIn("sha256", result.stderr)
        items = {i["id"]: i for i in json.loads(receipt.read_text())["workflows"]}
        self.assertTrue(items["pvt-agent"]["read"])
        self.assertEqual(
            items["pvt-agent"]["sha256"], hashlib.sha256(text.encode()).hexdigest()
        )
        self.assertFalse(items["neqsim-fluid-quality-check"]["read"])

    def test_offline_read_without_a_source_names_the_pinned_link(self):
        result = self.run_script(
            "catalog.py", "--read", "pvt-agent", "--kind", "agent", "--source",
            "community", env={"NEQSIM_CACHE": str(self.work / "empty-cache")},
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("22c0735c569d16b18e1fd0c05c67c78a626eeb49", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_checkout_on_another_revision_is_not_used(self):
        roots = self.work / "wrong-rev"
        repo = roots / "neqsim-community-agents"
        target = repo / "agents/pvt-agent/AGENT.md"
        target.parent.mkdir(parents=True)
        target.write_text("wrong revision\n")
        try:
            for command in (
                ["init", "-q"],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                 "--allow-empty", "-m", "x"],
            ):
                subprocess.run(["git", "-C", str(repo), *command], check=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        result = self.run_script(
            "catalog.py", "--read", "pvt-agent", "--kind", "agent", "--source",
            "community",
            env={"NEQSIM_WORKFLOW_ROOTS": str(roots),
                 "NEQSIM_CACHE": str(self.work / "empty-cache-2")},
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("wrong revision", result.stdout)

    def test_read_needs_exact_identity(self):
        result = self.run_script("catalog.py", "--read", "pvt-agent", check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--read requires", result.stderr)

    def test_uncharacterized_fluid_points_to_routing(self):
        result = self.run_script("fluid_library.py", "show", "reservoir-wet-gas-uncharacterized")
        self.assertIn("route.py", result.stdout)
        self.assertIn("bubble point", result.stdout)


if __name__ == "__main__":
    unittest.main()
