"""Replay 01 and 16 from the session archive. Keep transport timings separate from solver time."""

import asyncio
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


async def benchmark(folder):
    scripts = folder / "skills/neqsim/scripts"
    sys.path.insert(0, str(scripts))
    from mcp_session import available_tools, open_session, verified, resolve_jar
    from water_lab import check

    assert verified(resolve_jar()), "Benchmark requires the pinned release JAR"
    output = folder / "worked"
    subprocess.run([sys.executable, scripts / "water_lab.py", output], check=True)
    cases = json.loads((output / "results.json").read_text())
    assert [c["temperature_C"] for c in cases] == [20, 25, 30]
    assert "Water balance" in (output / "solution.md").read_text(encoding="utf-8")
    ElementTree.parse(output / "water.svg")
    args = json.loads((scripts.parent / "references/methane-water.json").read_text())
    start = perf_counter()
    times = []
    async with open_session() as session:
        tools = await available_tools(session)
        assert "runFlash" in tools
        startup = perf_counter() - start
        # Return to the original temperature to expose leaked JVM state.
        for case in [cases[0]] + cases * 4 + [cases[0]]:
            args["temperature"] = case["temperature_K"]
            t = perf_counter()
            response = await session.call_tool("runFlash", args)
            times.append(1000 * (perf_counter() - t))
            assert not response.isError
            payload = json.loads(response.content[0].text)
            assert (
                payload["status"] == "success"
                and payload["provenance"]["converged"] is True
            )
            assert payload["qualityGate"]["verdict"] == "passed"
            assert payload["data"]["flash"]["model"] == "CPA"
            assert sorted(payload["data"]["flash"]["phases"]) == ["aqueous", "gas"]
            fluid = payload["data"]["fluid"]
            flows = {}
            for phase in case["phases"]:
                name = phase["phase"]
                flow = fluid["conditions"][name]["molar flow"]
                assert flow["unit"] == "mole/hr"
                flows[name] = float(flow["value"])
                for component, expected in phase["composition"].items():
                    x = fluid["composition"][name][component]
                    assert x["unit"] == "mole fraction"
                    assert math.isclose(
                        float(x["value"]), expected, abs_tol=1e-8, rel_tol=0
                    )
            for phase in case["phases"]:
                assert (
                    abs(
                        flows[phase["phase"]] / sum(flows.values())
                        - phase["mole_fraction"]
                    )
                    <= 1e-8
                )
    warm = sorted(times[1:])
    print(
        json.dumps(
            {
                "tools": len(tools),
                "startup_and_discovery_s": startup,
                "first_flash_ms": times[0],
                "warm_calls": len(warm),
                "warm_median_ms": statistics.median(warm),
                "warm_max_ms": max(warm),
            }
        )
    )
    for field in ("composition", "fugacity_coefficients"):
        broken = json.loads(json.dumps(cases[0]))
        broken["phases"][0][field]["water"] *= 0.5
        try:
            check(broken)
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid {field}")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        with ZipFile(ROOT / "dist/neqsim.zip") as bundle:
            bundle.extractall(tmp)
        asyncio.run(benchmark(Path(tmp)))
