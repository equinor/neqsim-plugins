"""Resolve public workflows and execute the local reservoir-to-export reference case."""

import argparse
import asyncio
import csv
from importlib.metadata import version
import json
import math
from pathlib import Path
import re
import sys

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

REFS = Path(__file__).resolve().parents[1] / "references"
ROLES = {
    "pvt-agent": (r"\b(pvt|flash|fluid|composition|phase)\b", (), "checked fluid"),
    "reservoir-to-facility-screening-agent": (
        r"reservoir|well|tie.in|subsea|field",
        ("pvt-agent",),
        "host inlet",
    ),
    "flow-assurance-engineer-agent": (
        r"hydrate|wax|flow assurance",
        ("pvt-agent",),
        "operating margins",
    ),
    "process-engineer-agent": (
        r"process|separator|separation|compress|export|plant",
        ("pvt-agent",),
        "balanced process",
    ),
    "production-optimization-agent": (
        r"optim|constraint|capacity|bottleneck|screen",
        ("process-engineer-agent",),
        "feasible operating points",
    ),
    "process-study-report": (r"report|diagram|pfd|deliverable", (), "study report"),
}


def plan(request, refs=REFS):
    metadata = json.loads((refs / "workflows.json").read_text(encoding="utf-8"))
    pins = json.loads((refs / "sources.json").read_text())
    with (refs / "catalog.tsv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))

    def resolve(kind, name, owner=None):
        matches = [r for r in rows if r["id"] == name and r["kind"] == kind]
        scoped = [r for r in matches if r["repo"] == owner]
        if len(scoped or matches) != 1:
            raise ValueError(f"Missing or ambiguous {kind}: {name}")
        r = (scoped or matches)[0]
        key = r["repo"] + "/" + r["path"]
        return {"id": name, "revision": pins[r["repo"]], "source": key}, metadata[key]

    wanted = {
        name
        for name, (pattern, _, _) in ROLES.items()
        if re.search(pattern, request, re.I)
    }
    if not wanted:
        raise ValueError(
            "No supported study intent. Search the full catalog before selecting a specialist."
        )
    result = {}

    def add(name):
        if name in result:
            return
        _, deps, output = ROLES[name]
        dependencies = list(deps)
        if (
            name == "process-engineer-agent"
            and "reservoir-to-facility-screening-agent" in wanted
        ):
            dependencies.append("reservoir-to-facility-screening-agent")
        if name == "process-study-report":
            dependencies = list(result)
        for dep in dependencies:
            add(dep)
        item, meta = resolve("agent", name)
        owner = (
            "neqsim"
            if item["source"].startswith("neqsim/")
            else "neqsim-community-skills"
        )
        skills = {}

        def include(key, stack):
            if key in stack:
                raise ValueError("Cyclic skill dependency: " + key)
            if key not in skills:
                skill, details = resolve("skill", key, owner)
                for child in details.get("required_skills", []):
                    include(child, stack + [key])
                skills[key] = skill

        for key in meta.get("required_skills", []):
            include(key, [])
        result[name] = {
            **item,
            "requires": dependencies,
            "handoff": output,
            "skills": list(skills.values()),
        }

    for name in ROLES:
        if name in wanted:
            add(name)
    return list(result.values())


def preflight(feed):
    from local_first import execute

    args = {
        "components": json.dumps(feed),
        "temperature": 353.15,
        "temperatureUnit": "K",
        "pressure": 160.0,
        "pressureUnit": "bara",
        "flashType": "TP",
        "eos": "SRK",
    }
    result = asyncio.run(execute("runFlash", args, allow_lab=False))
    if result["failed"]:
        raise ValueError(
            "Feed flash failed. Inspect local MCP response before continuing."
        )
    payload = json.loads(result["response"]["content"][0]["text"])
    if (
        payload["status"] != "success"
        or payload["provenance"]["converged"] is not True
        or payload["qualityGate"]["verdict"] != "passed"
        or payload["data"]["flash"]["model"] != "SRK"
    ):
        raise ValueError("Inconsistent SRK flash")
    return dict(
        route=result["route"],
        arguments=args,
        flash=payload["data"]["flash"],
        warnings=payload.get("warnings", []),
    )


def choose(cases, kw, kg_h):
    for case in cases:
        case["constraints"] = {
            "shaft_power": case["power_kW"] <= kw,
            "condensate_return": case["train"]["recycle_kg_h"] <= kg_h,
            "delivery": case["streams"]["Delivery"]["bara"] >= 95,
        }
    feasible = [r for r in cases if all(r["constraints"].values())]
    return (
        min(feasible, key=lambda r: r["power_kW"])["train"]["mp_bara"]
        if feasible
        else None
    )


def field(output, kw, kg_h):
    if not all(math.isfinite(x) and x > 0 for x in (kw, kg_h)):
        raise ValueError("Limits must be finite and positive")
    if output.exists():
        raise FileExistsError(output)
    workflow = plan("reservoir to export process optimization report")
    # Start stdio before loading the Python binding or JVM.
    from field_data import FEED

    flash = preflight(FEED)
    from field_model import gather, export
    from field_report import write_report

    study = {
        "schema": 1,
        "engine": version("neqsim"),
        "workflow": workflow,
        "feed": FEED,
        "preflight": flash,
        "route": "local-jpype",
        "limits": {"kW": kw, "kg_h": kg_h, "min_bara": 95},
        "snapshots": [],
    }
    for pressure in (240, 220):
        inlet, streams = gather(pressure)
        cases = [export(inlet, streams, mp) for mp in (8, 12, 16)]
        selected = choose(cases, kw, kg_h)
        study["snapshots"].append(
            dict(reservoir_bara=pressure, cases=cases, selected_mp_bara=selected)
        )
    encoded = json.dumps(study, indent=2, allow_nan=False)
    output.mkdir(parents=True)
    (output / "case.json").write_text(encoded + "\n", encoding="utf-8")
    write_report(study, output)
    return [s["selected_mp_bara"] for s in study["snapshots"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan")
    mode.add_argument(
        "--field", type=Path, help="Run the fixed public field study in a new directory"
    )
    parser.add_argument("--power-kw", type=float, default=1800)
    parser.add_argument("--return-kg-h", type=float, default=2500)
    args = parser.parse_args()
    if args.field:
        print(
            "Selected MP pressure (bara) at 240 and 220 bara",
            field(args.field, args.power_kw, args.return_kg_h),
        )
    else:
        print(json.dumps(plan(args.plan), indent=2))
