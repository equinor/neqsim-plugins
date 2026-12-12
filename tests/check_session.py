"""Verify the installable ZIP, upstream PVT composition check and Python/Java parity."""

import csv
import json
import math
import struct
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from fluid_quality_check import FluidQualityChecker

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.check_output(args, text=True)


def check_catalog(scripts):
    """Check workflow discovery from the extracted package without starting Java."""

    def search(*args):
        return run(sys.executable, scripts / "catalog.py", *args).splitlines()

    assert any(
        line.startswith("agent\tnotebook-example\t")
        for line in search("Notebook", "--kind", "agent", "--source", "core")
    )
    query = "TRAIN separator"
    revisions = json.loads((scripts.parent / "references/sources.json").read_text())
    matches = search(query, "--kind", "skill")
    for source, repo in (("core", "neqsim"), ("community", "neqsim-community-skills")):
        prefix = f"skill\tneqsim-forward-separator-train\thttps://github.com/equinor/{repo}/blob/{revisions[repo]}/"
        selected = search(query, "--kind", "skill", "--source", source)
        assert any(line.startswith(prefix) for line in selected)
        assert all(line in matches and f"/{repo}/blob/" in line for line in selected)
    assert not search("separator nonexistent-workflow")
    details = [
        json.loads(line)
        for line in search(
            "characterization composition",
            "--kind",
            "agent",
            "--source",
            "community",
            "--details",
        )
    ]
    agent = next(item for item in details if item["id"] == "pvt-agent")
    assert "neqsim-fluid-quality-check" in agent["required_skills"]
    assert "neqsim-benchmark-reference-data" in agent["context_skills"]


def main():
    with (
        TemporaryDirectory() as tmp,
        ZipFile(ROOT / "dist/neqsim.zip") as archive,
    ):
        manifest = json.loads(archive.read("plugin.json"))
        assert "local_first.py" in archive.read("README.md").decode("utf-8")
        codex = json.loads(archive.read(".codex-plugin/plugin.json"))
        claude = json.loads(archive.read(".claude-plugin/plugin.json"))
        for field in ("name", "version", "description", "license"):
            assert manifest[field] == codex[field] == claude[field], (
                f"Manifest mismatch for {field}: root={manifest[field]!r}, "
                f"Codex={codex[field]!r}, Claude={claude[field]!r}"
            )
        # Direct marketplace installs use the tracked Claude manifest, not the ZIP.
        tracked_claude = json.loads(
            (ROOT / "plugins/neqsim/.claude-plugin/plugin.json").read_text()
        )
        for field in ("name", "version", "description", "license"):
            assert (
                tracked_claude[field] == manifest[field]
            ), f"Tracked Claude manifest mismatch for {field}"
        assert claude == tracked_claude
        listing = manifest["extensions"]["com.openai"]["interface"]
        assert listing == codex["interface"] and listing["displayName"] == "NeqSim"
        assert 0 < len(listing["shortDescription"]) <= 30
        assert 0 < len(listing["longDescription"]) <= 4000
        for field in ("logo", "composerIcon"):
            path = listing[field]
            assert path.startswith("./assets/")
            image = archive.read(path[2:])
            assert image.startswith(b"\x89PNG\r\n\x1a\n") and len(image) <= 5 * 1024**2
            width, height = struct.unpack_from(">II", image, 16)
            assert width == height and 48 <= width <= 4096
        archive.extractall(tmp)
        scripts = Path(tmp) / "skills/neqsim/scripts"
        check_catalog(scripts)
        assert (scripts.parent / "references/engineering-history.md").is_file()
        with TemporaryDirectory() as project:
            history = [
                sys.executable,
                scripts / "engineering_history.py",
                "--db",
                Path(project) / "history.sqlite",
            ]
            assert json.loads(run(*history, "init")) == {"schema_version": 1}
            assert json.loads(run(*history, "search", "separation")) == []
        result = json.loads(run(sys.executable, scripts / "flash.py"))
        assert result["neqsim_python_version"] == "3.31.0"
        example = scripts.parent / "references/methane-water.json"
        with example.open() as args:
            response = json.loads(
                subprocess.check_output(
                    [sys.executable, scripts / "mcp_session.py", "--call", "runFlash"],
                    stdin=args,
                    text=True,
                )
            )
        # Disable site-packages so an installed SDK cannot mask a dependency.
        with example.open() as args:
            routed = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-S",
                        scripts / "local_first.py",
                        "runFlash",
                        "--require-mcp",
                    ],
                    stdin=args,
                    text=True,
                )
            )
        assert routed["route"] == "local-stdio" and not routed["failed"]
        # Verify the SDK-free transport against the real pinned Java runner.
        with example.open() as args:
            stdio_response = json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-S",
                        scripts / "mcp_stdio.py",
                        "--call",
                        "runFlash",
                    ],
                    stdin=args,
                    text=True,
                )
            )
        assert not stdio_response.get("isError")
        stdio_payload = json.loads(stdio_response["content"][0]["text"])
        assert stdio_payload["status"] == "success"
        assert stdio_payload["provenance"]["converged"]
        advertised = json.loads(
            run(sys.executable, "-S", scripts / "mcp_stdio.py", "--list")
        )
        assert {"runFlash", "runProcess", "sizeEquipment", "generateReport"} <= set(
            advertised
        )
        process = {
            "fluid": {
                "model": "SRK",
                "temperature": 298.15,
                "pressure": 50.0,
                "mixingRule": "classic",
                "components": {"methane": 0.85, "ethane": 0.10, "propane": 0.05},
            },
            "process": [
                {
                    "type": "Stream",
                    "name": "feed",
                    "properties": {"flowRate": [10000.0, "kg/hr"]},
                },
                {"type": "Separator", "name": "HP Sep", "inlet": "feed"},
            ],
        }
        process_response = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-S",
                    scripts / "mcp_stdio.py",
                    "--call",
                    "runProcess",
                ],
                input=json.dumps({"processJson": process}),
                text=True,
            )
        )
        assert not process_response.get("isError")
        process_payload = json.loads(process_response["content"][0]["text"])
        assert process_payload["status"] == "success", process_payload
        assert process_payload["provenance"]["converged"], process_payload
        assert not response.get("isError")
        payload = json.loads(response["content"][0]["text"])
        assert payload["status"] == "success" and payload["provenance"]["converged"]
        assert (
            payload["tool"] == "runFlash"
            and payload["qualityGate"]["verdict"] == "passed"
        )
        for name in (
            "pvt-agent",
            "neqsim-fluid-quality-check",
            "anp-regulatory-agent",
            "engineering-3d-illustration-agent",
            "subsea-illustration-agent",
            "subsea-layout-screening-agent",
            "neqsim-engineering-3d-illustration",
            "neqsim-subsea-3d-illustration",
            "neqsim-reservoir-surface-coupling",
            "neqsim-plugin-status",
            "neqsim-anp-natural-gas-specification",
            "neqsim-anp-regulatory-framework",
        ):
            assert name in run(sys.executable, scripts / "catalog.py", name)
        refs = scripts.parent / "references"
        with (refs / "catalog.tsv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        meta = json.loads((refs / "workflows.json").read_text(encoding="utf-8"))
        skills = {row["id"] for row in rows if row["kind"] == "skill"}
        agents = {}
        for row in rows:
            if row["repo"] != "neqsim-community-agents":
                continue
            info = meta[row["repo"] + "/" + row["path"]]
            for field in ("required_skills", "context_skills"):
                expected = sorted(set(info.get(field, [])) - skills)
                assert info.get("missing_" + field, []) == expected
            agents[row["id"]] = info.get("missing_required_skills", [])
        visible = run(
            sys.executable,
            scripts / "catalog.py",
            "--kind",
            "agent",
            "--source",
            "community",
        )
        assert {line.split("\t")[1] for line in visible.splitlines()} == {
            name for name, missing in agents.items() if not missing
        }
    with ZipFile(ROOT / "dist/neqsim-public-packs.zip") as archive:
        assert json.loads(archive.read("unavailable-agents.json")) == {
            name: missing for name, missing in agents.items() if missing
        }
        members = set(archive.namelist())
        assert (
            "neqsim-community/skills/neqsim-subsea-3d-illustration/"
            "src/subsea_3d_illustration/viewer_template.html" in members
        )
        for name, missing in agents.items():
            for path in (
                f"agents/{name}.md",
                f"com.github.copilot/agents/{name}.agent.md",
            ):
                assert (f"neqsim-community/{path}" in members) == (not missing), name
        for row in rows:
            if row["repo"] == "neqsim-community-skills":
                assert f"neqsim-community/skills/{row['id']}/SKILL.md" in members
        for package in ("neqsim", "neqsim-community"):
            full_manifest = json.loads(archive.read(f"{package}/plugin.json"))
            assert full_manifest["version"] == manifest["version"]
        properties = archive.read(
            "neqsim/servers/neqsim-mcp-server.properties"
        ).decode()
        assert "version=3.31.0\n" in properties
        assert "jar=neqsim-mcp-server-3.31.0-runner.jar\n" in properties
    checker = FluidQualityChecker(required_components=("methane", "water"))
    assert checker.check(result["feed_mole_fraction"]).is_usable
    assert not checker.check({"methane": 0.9, "water": -0.1}).is_usable

    wheel = distribution("neqsim")
    jars = [wheel.locate_file(p) for p in wheel.files if str(p).endswith(".jar")]
    assert len(jars) == 1
    lines = run("java", "-cp", jars[0], ROOT / "tests/FlashReference.java").splitlines()
    java = {}
    for line in lines:
        if line.startswith("PHASE\t"):
            _, phase, beta, methane, water = line.split("\t")
            java[phase] = [float(beta), float(methane), float(water)]
    phases = result["phases"]
    assert len(phases) == 2 and {p["phase"] for p in phases} == set(java) == {
        "gas",
        "aqueous",
    }
    assert set(payload["data"]["flash"]["phases"]) == set(java)
    assert payload["data"]["flash"]["numberOfPhases"] == 2
    fluid = payload["data"]["fluid"]
    flows = {
        name: float(fluid["conditions"][name]["molar flow"]["value"]) for name in java
    }
    assert all(
        fluid["conditions"][name]["molar flow"]["unit"] == "mole/hr" for name in java
    )
    for phase in phases:
        composition = phase["composition"]
        actual = [phase["mole_fraction"], composition["methane"], composition["water"]]
        name = phase["phase"]
        mcp = [flows[name] / sum(flows.values())]
        for component in ("methane", "water"):
            entry = fluid["composition"][name][component]
            assert entry["unit"] == "mole fraction"
            mcp.append(float(entry["value"]))
        assert all(
            math.isclose(a, b, abs_tol=1e-8, rel_tol=0)
            for a, b in zip(actual, mcp, strict=True)
        )
        assert all(
            math.isclose(a, b, abs_tol=1e-10, rel_tol=0)
            for a, b in zip(actual, java[phase["phase"]], strict=True)
        )
    # The direct API also exposes component fugacity coefficients. Check equality of
    # x_i * phi_i across the two equilibrium phases at their common pressure.
    for name in result["feed_mole_fraction"]:
        activities = [
            p["composition"][name] * p["fugacity_coefficients"][name] for p in phases
        ]
        assert activities[0] > 0 and math.isclose(*activities, abs_tol=0, rel_tol=1e-5)
    assert java["gas"][1] > 0.99 and java["aqueous"][2] > 0.99
    print(json.dumps(result, indent=2))
    for study in ("flow.py", "transient.py", "separation.py", "co2.py"):
        subprocess.run([sys.executable, ROOT / "benchmarks" / study], check=True)
    for test in (
        "test_public_sources.py",
        "test_mcp_status.py",
        "benchmark_session.py",
        "enterprise_example.py",
        "enterprise_upgrade.py",
        "test_local_workflows.py",
    ):
        subprocess.run([sys.executable, ROOT / "tests" / test], check=True)


if __name__ == "__main__":
    main()
