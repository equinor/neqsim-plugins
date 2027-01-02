"""Verify the installable ZIP, upstream PVT composition check and Python/Java parity."""

import csv
import hashlib
import json
import math
import os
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


def check_flash_batch(scripts, example):
    """Compare deliberate model choices and keep an invalid batch atomic at input."""
    command = [
        sys.executable,
        "-I",
        "-S",
        scripts / "mcp_stdio.py",
        "--batch",
        "runFlash",
    ]
    case = json.loads(example.read_text(encoding="utf-8"))
    feed = json.loads(case["components"])
    cases = [dict(case, components=feed), dict(case, eos="PR")]
    output = subprocess.check_output(command, input=json.dumps(cases), text=True)
    cpa, pr = [
        json.loads(json.loads(line)["content"][0]["text"])
        for line in output.splitlines()
    ]
    for response, request in zip((cpa, pr), cases):
        assert response["status"] == "success" and response["provenance"]["converged"]
        assert response["data"]["flash"]["model"] == request["eos"]
        overall = response["data"]["fluid"]["composition"]["overall"]
        assert {k: float(v["value"]) for k, v in overall.items()} == feed
    assert cpa["qualityGate"]["verdict"] == "passed"
    assert pr["qualityGate"]["verdict"] == "warning"
    assert pr["qualityGate"]["engineeringReviewRequired"] is True
    assert pr["provenance"]["applicabilityWarnings"]

    for change, message in (
        (
            {"components": '{"methane":0.9,"water":0.1,"water":0.3}'},
            "Duplicate JSON field",
        ),
        ({"components": {"methane": 0.9, "water": 0.01}}, "Mole fractions must sum"),
        ({"mixingRule": 1}, "Fields not advertised by runFlash: mixingRule"),
    ):
        invalid = [cases[0], {**cases[1], **change}]
        failed = subprocess.run(
            command, input=json.dumps(invalid), capture_output=True, text=True
        )
        assert failed.returncode and not failed.stdout, "A partial result escaped"
        assert "Invalid case 2: " + message in failed.stderr, failed.stderr

    # Exercise the real SDK task groups as well as the standard-library CLI.
    # An ignored option must produce one actionable error and no result.
    for cli in (
        [scripts / "local_first.py"],
        [scripts / "mcp_session.py", "--call"],
        ["-I", "-S", scripts / "local_first.py"],
    ):
        rejected = subprocess.run(
            [sys.executable, *cli, "runFlash"],
            input=json.dumps(dict(case, mixingRule=1)),
            capture_output=True,
            text=True,
        )
        assert rejected.returncode and not rejected.stdout
        assert (
            "not advertised by runFlash: mixingRule" in rejected.stderr
        ), rejected.stderr
        assert "Traceback" not in rejected.stderr, rejected.stderr


def check_pinned_calculation_regressions(scripts):
    """Exercise the published runner through the installed standard-library client."""
    client = [sys.executable, "-I", "-S", scripts / "mcp_stdio.py", "--call"]

    def call(tool, args, status):
        reply = subprocess.run(
            [*client, tool], input=json.dumps(args), text=True, capture_output=True
        )
        assert reply.returncode == (0 if status == "success" else 1), reply.stderr
        envelope = json.loads(reply.stdout)
        assert not envelope.get("isError"), envelope
        result = json.loads(envelope["content"][0]["text"])
        assert result["status"] == status, result
        return result

    base = json.loads(
        (scripts.parent / "library/core/gas-compression-export.json").read_text()
    )
    power = "stage 1.power"
    unknown = "stage 1.outTemperature"
    study = call(
        "runParametricStudy",
        {
            "studyJson": {
                "baseProcess": base,
                "sweeps": [
                    {
                        "address": "feed.flowRate",
                        "unit": "kg/hr",
                        "values": [100000, 50000, 0, -20000],
                    }
                ],
                "outputs": [
                    {"address": power, "unit": "kW"},
                    {"address": unknown, "unit": "C"},
                ],
            }
        },
        "success",
    )
    assert study["qualityGate"]["verdict"] == "warning", study
    assert study["totalCases"] == 4 and study["convergedCases"] == 3, study
    high, half, zero, rejected = study["cases"]
    for case in (high, half, zero):
        assert case["converged"] and case["valid"], case
        assert unknown in case["outputErrors"], case
    assert high["outputs"][power] > 0.0
    assert math.isclose(
        high["outputs"][power], 2 * half["outputs"][power], rel_tol=1e-7
    )
    assert zero["outputs"][power] == 0.0
    assert not rejected["converged"] and not rejected.get("outputs"), rejected
    assert (
        "feed.flowRate" in rejected["error"] and "physical limits" in rejected["error"]
    )
    assert study["outputSummary"][power]["sampleCount"] == 3, study

    dose = call(
        "runFlowAssurance",
        {
            "flowAssuranceJson": {
                "analysis": "hydrateDose",
                "model": "CPA",
                "components": {"methane": 0.98, "water": 0.02},
                "inhibitor": "MEG",
                "waterBasis": "freeWater",
                "pressure_bara": 80.0,
                "temperature_C": 5.0,
                "requiredMargin_C": 3.0,
                "waterKgPerHour": 50.0,
                "maxKgPerKgWater": 0.0,
            }
        },
        "error",
    )
    assert dose["qualityGate"]["verdict"] == "failed", dose
    assert any(
        "maxKgPerKgWater must be greater than 0" in e["message"] for e in dose["errors"]
    ), dose


def check_envelope_options(scripts):
    # The pinned Java binding ignores extra arguments. A later unsupported
    # setting must stop the whole input before the first tool invocation.
    args = {
        "components": {"methane": 0.85, "ethane": 0.10, "propane": 0.05},
        "eos": "SRK",
    }
    bad = dict(args, mixingRule=7)
    for cli, request in (
        (["-I", "-S", scripts / "mcp_stdio.py", "--batch"], [args, bad]),
        ([scripts / "local_first.py"], bad),
    ):
        result = subprocess.run(
            [sys.executable, *cli, "getPhaseEnvelope"],
            input=json.dumps(request),
            text=True,
            capture_output=True,
        )
        assert result.returncode and not result.stdout
        assert (
            "Fields not advertised by getPhaseEnvelope: mixingRule" in result.stderr
        ), result.stderr


def check_native_batch(scripts, example):
    """Compare runBatch to the fixed case and retain a model warning and partial failure."""
    case = json.loads(example.read_bytes())
    rows = [
        {
            "temperature": {"value": t, "unit": "C"},
            "pressure": {"value": 40, "unit": "bara"},
        }
        for t in (20, 25, 30)
    ]
    rows.append(dict(rows[0], model="PR"))
    batch = {
        "components": json.loads(case["components"]),
        "flashType": "TP",
        "eos": "CPA",
        "cases": rows,
    }
    command = [
        sys.executable,
        "-I",
        "-S",
        scripts / "mcp_stdio.py",
        "--call",
        "runBatch",
    ]

    def call(args, success):
        result = subprocess.run(
            command, input=json.dumps(args), capture_output=True, text=True
        )
        assert (result.returncode == 0) == success, (result.stderr, result.stdout[:1500])
        return json.loads(json.loads(result.stdout)["content"][0]["text"])

    response = call(batch, True)
    results = response["results"]
    assert response["data"].get("results", results) == results
    # Same SRK-CPA release as case 01. Allow 1e-8 absolute mole fraction.
    for row, ppm in zip(
        results[:3], (686.814379, 919.537581, 1218.708269), strict=True
    ):
        gas = row["fluid"]["composition"]["gas"]
        assert abs(float(gas["water"]["value"]) * 1e6 - ppm) <= 0.01
    assert results[3]["qualityGate"]["verdict"] == "warning"
    assert results[3]["flash"]["model"] == "PR"

    invalid = dict(
        batch,
        cases=json.dumps([rows[0], dict(rows[1], temperature=25, temperatureUnit="C")]),
    )
    rejected = subprocess.run(
        command, input=json.dumps(invalid), text=True, capture_output=True
    )
    assert rejected.returncode and not rejected.stdout and "cases[1]" in rejected.stderr
    partial = [rows[0], dict(rows[1], components={"unknown_lab_species": 1}), rows[2]]
    failed = call(
        dict(batch, components=case["components"], cases=json.dumps(partial)), False
    )
    assert failed["status"] == "partial"
    assert failed["summary"]["failedCaseIndices"] == [1]
    assert [r["status"] for r in failed["results"]] == ["success", "error", "success"]

    # The 3.32.0 default response limit trims this study when sent as
    # one call. Plan groups up front, including a short final group.
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "study.jsonl"
        sweep = rows[:3] * 10 + [rows[3]]
        request = json.dumps(dict(batch, cases=json.dumps(sweep)))
        receipt = json.loads(
            subprocess.check_output(
                [*command, "--chunk-size", "6", "--output", output],
                input=request,
                text=True,
            )
        )
        assert receipt["cases"] == 31 and receipt["chunks"] == 6
        raw = output.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        assert receipt["artifact_sha256"] == digest
        records = [json.loads(line) for line in raw.splitlines()]
        assert [r["offset"] for r in records] == list(range(0, 31, 6))
        seen = []
        for record in records:
            part = json.loads(record["response"]["content"][0]["text"])
            for row in part["results"]:
                index = record["offset"] + row["caseIndex"]
                seen.append(index)
                expected = results[index % 3 if index < 30 else 3]
                assert row["flash"] == expected["flash"]
                assert row["qualityGate"] == expected["qualityGate"]
                assert row["fluid"]["composition"] == expected["fluid"]["composition"]
        assert seen == list(range(31))
        verify = [
            *command[:4],
            "--verify-chunks",
            output,
            "--chunk-size",
            "6",
            "--sha256",
        ]
        offline = {**os.environ, "PATH": "", "NEQSIM_MCP_JAR": "missing.jar"}
        checked = json.loads(
            subprocess.check_output(
                [*verify, digest], input=request, text=True, env=offline
            )
        )
        assert (
            checked["operation"] == "transfer_checked" and checked["executed"] is False
        )
        replay = [
            *command[:4],
            "--replay-chunks",
            output,
            "--chunk-size",
            "6",
            "--runner-sha256",
            receipt["runner_sha256"],
            "--sha256",
        ]
        repeated = json.loads(
            subprocess.check_output([*replay, digest], input=request, text=True)
        )
        assert repeated["operation"] == "replayed" and repeated["executed"] is True
        assert (
            repeated["cases"] == 31
            and repeated["runner_sha256"] == receipt["runner_sha256"]
        )

        # A recomputed digest can validate a transfer containing a stale
        # state. Keep both compatibility copies coherent and independently
        # re-run the original input to catch it.
        first = records[0]["response"]["content"][0]
        payload = json.loads(first["text"])
        for block in (payload, payload["data"]):
            if "results" not in block:
                continue
            row = block["results"][0]
            for view in (row, row["data"]):
                view["fluid"] = block["results"][1]["fluid"]
        first["text"] = json.dumps(payload)
        changed = b"".join((json.dumps(r) + "\n").encode() for r in records)
        output.write_bytes(changed)
        proof = hashlib.sha256(changed).hexdigest()
        subprocess.run(
            [*verify, proof],
            input=request,
            text=True,
            env=offline,
            capture_output=True,
            check=True,
        )
        mismatch = subprocess.run(
            [*replay, proof], input=request, text=True, capture_output=True
        )
        assert (
            mismatch.returncode
            and not mismatch.stdout
            and "Replay mismatch at offset 0" in mismatch.stderr
        ), mismatch.stderr
        lines = raw.splitlines(keepends=True)
        output.write_bytes(b"".join(lines[:-1]))
        incomplete = subprocess.run(
            [*replay, digest],
            input=request,
            text=True,
            env=offline,
            capture_output=True,
        )
        assert (
            incomplete.returncode
            and not incomplete.stdout
            and "Incomplete sweep" in incomplete.stderr
        )
        output.write_bytes(raw)
        wrong = subprocess.run(
            [*replay, "0" * 64],
            input=request,
            text=True,
            env=offline,
            capture_output=True,
        )
        assert (
            wrong.returncode and not wrong.stdout and "SHA-256 mismatch" in wrong.stderr
        )
        for changed, proof in (
            (raw, "0" * 64),
            (b"".join(lines[:-1]), None),
            (raw + lines[0], None),
            (b"".join(reversed(lines)), None),
            (raw.replace(b'"offset": 0', b'"offset": false', 1), None),
            (raw.replace(b'"eos": "CPA"', b'"eos": "PR"', 1), None),
        ):
            output.write_bytes(changed)
            bad = subprocess.run(
                [*verify, proof or hashlib.sha256(changed).hexdigest()],
                input=request,
                text=True,
                env=offline,
                capture_output=True,
            )
            assert bad.returncode and not bad.stdout, bad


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


def check_launch_policy(scripts):
    """Exercise both installed clients against the runner's read-only profile query."""
    request = b'{"profileJson":{"action":"getActive"}}'
    marker = b"fictional-launch-marker"
    for client, flags in (("mcp_stdio.py", ["-S"]), ("mcp_session.py", [])):
        command = [
            sys.executable, *flags, scripts / client, "--call", "manageIndustrialProfile"
        ]
        env = dict(os.environ, NEQSIM_MCP_PROFILE="ENTERPRISE")
        result = subprocess.run(
            command, input=request, capture_output=True, env=env, check=True
        )
        profile = json.loads(json.loads(result.stdout)["content"][0]["text"])
        assert profile["status"] == "success" and profile["activeMode"] == "ENTERPRISE"
        # Submit a real case from the extracted installation in a fresh
        # managed JVM. The successful probe above must not be reused.
        flash = subprocess.run(
            [sys.executable, *flags, scripts / client, "--call", "runFlash"],
            input=(scripts.parent / "references/methane-water.json").read_bytes(),
            capture_output=True,
            env=env,
            check=True,
        )
        payload = json.loads(json.loads(flash.stdout)["content"][0]["text"])
        assert payload["status"] == "success" and payload["provenance"]["converged"]
        assert payload["data"]["flash"]["model"] == "CPA"
        for key, value in (
            ("NEQSIM_MCP_PROFILE", "ENTERPRIZE"),
            ("_JAVA_OPTIONS", "-Dneqsim.mcp.profile=ENTERPRISE"),
            ("NEQSIM_MCP_JAVA_OPTS", "-Dneqsim.mcp.profile=ENTERPRISE"),
            ("JAVA_TOOL_OPTIONS", "-Dneqsim.mcp.adminToken=" + marker.decode()),
            ("JDK_JAVA_OPTIONS", "-Dneqsim.mcp.apiKey=" + marker.decode()),
        ):
            denied = subprocess.run(
                command, input=request, capture_output=True, check=False,
                env={**os.environ, key: value},
            )
            assert denied.returncode and not denied.stdout, (client, key)
            assert b"local MCP" in denied.stderr and marker not in denied.stderr
            assert b"Traceback" not in denied.stderr


def session_flash(scripts, example, *, sdk):
    # Force JVM diagnostics during startup. Neither client may discard a
    # non-JSON line and subsequently count discovery as a clean exchange.
    command = [sys.executable]
    if not sdk:
        command.append("-S")
    client = "mcp_session.py" if sdk else "mcp_stdio.py"
    env = os.environ.copy()
    options = env.get("JAVA_TOOL_OPTIONS", "-Xmx384m -XX:ActiveProcessorCount=2")
    env["JAVA_TOOL_OPTIONS"] = options + " -Xlog:gc=info:stdout -Xlog:gc=info:stderr"
    result = subprocess.run(
        [*command, scripts / client, "--call", "runFlash"],
        input=example.read_bytes(),
        capture_output=True,
        env=env,
        check=True,
    )
    assert b"Ignoring non-JSON" not in result.stderr, client
    assert b"Failed to parse JSONRPC" not in result.stderr, client
    assert b"[gc" in result.stderr, "Expected JVM diagnostics on stderr"
    return json.loads(result.stdout)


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
        for suite in ("test_e300_case.py", "test_e300_native.py"):
            subprocess.check_call(
                [sys.executable, ROOT / "tests" / suite],
                env={
                    **os.environ,
                    "NEQSIM_CASE_SCRIPTS": str(scripts.resolve()),
                    "NEQSIM_CASE_NATIVE": "1",
                    "NEQSIM_CASE_STDIO": "1",
                },
            )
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
        assert result["neqsim_python_version"] == "3.32.0"
        example = scripts.parent / "references/methane-water.json"
        check_launch_policy(scripts)
        response = session_flash(scripts, example, sdk=True)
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
        stdio_response = session_flash(scripts, example, sdk=False)
        assert not stdio_response.get("isError")
        stdio_payload = json.loads(stdio_response["content"][0]["text"])
        assert stdio_payload["status"] == "success"
        assert stdio_payload["provenance"]["converged"]
        check_flash_batch(scripts, example)
        check_pinned_calculation_regressions(scripts)
        subprocess.run(
            [sys.executable, "-IS", ROOT / "tests/check_recompression.py", scripts],
            check=True,
        )
        check_envelope_options(scripts)
        check_native_batch(scripts, example)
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
        sys.path.insert(0, str(scripts))
        from workflow_registry import required_repo

        skills = {(row["repo"], row["id"]) for row in rows if row["kind"] == "skill"}
        names = {name for _, name in skills}
        agents = {}
        for row in rows:
            if row["repo"] != "neqsim-community-agents":
                continue
            info = meta[row["repo"] + "/" + row["path"]]
            missing = sorted(
                name
                for name in info.get("required_skills", [])
                if (required_repo(row, name), name) not in skills
            )
            assert info.get("missing_required_skills", []) == missing
            assert info.get("missing_context_skills", []) == sorted(
                set(info.get("context_skills", [])) - names
            )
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
        assert "version=4.0.0-alpha.2\n" in properties
        assert "jar=neqsim-mcp-server-4.0.0-alpha.2-runner.jar\n" in properties
        assert "neqsim/servers/_runtime_release.py" in members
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
        "test_catalog_discovery.py",
        "test_envelope.py",
        "test_hydrate.py",
        "test_workflow_registry.py",
        "test_routing.py",
        "test_routing_prompts.py",
        "test_score_routing.py",
        "test_pvt_handoff.py",
        "test_flow_runner.py",
        "test_reservoir_pack.py",
        "test_mcp_status.py",
        "test_report_issue.py",
        "test_offline_replay.py",
        "benchmark_session.py",
        "test_gas_water.py",
        "enterprise_example.py",
        "enterprise_upgrade.py",
        "test_local_workflows.py",
    ):
        subprocess.run([sys.executable, ROOT / "tests" / test], check=True)


if __name__ == "__main__":
    main()
