"""Exercise public NeqSim MCP calculations from the packed session."""

import asyncio
import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
GAS = {
    "methane": 0.85,
    "ethane": 0.08,
    "propane": 0.04,
    "n-butane": 0.02,
    "n-heptane": 0.01,
}


async def study(scripts):
    sys.path.insert(0, str(scripts))
    from mcp_session import (
        open_session,
        available_tools,
        response_failed,
        resolve_jar,
        verified,
        RELEASE,
    )

    if not verified(resolve_jar()):
        raise ValueError("Expected pinned MCP runner")
    results = {"release": RELEASE, "runs": []}
    async with open_session() as session:
        tools = await available_tools(session)

        async def call(name, **args):
            if name not in tools:
                raise ValueError(f"Missing {name}")
            response = await session.call_tool(name, args)
            p = json.loads(response.content[0].text)
            if (
                response_failed(response)
                or p["status"] != "success"
                or p["tool"] != name
                or p["provenance"]["converged"] is not True
                or p["qualityGate"]["verdict"] != "passed"
            ):
                raise ValueError(f"Review {name} result: {p}")
            results["runs"].append({"tool": name, "arguments": args, "response": p})
            return p["data"]

        envelope = await call("getPhaseEnvelope", components=json.dumps(GAS), eos="SRK")
        points = envelope["envelope"]
        assert len(points) == envelope["numberOfPoints"]
        assert {"bubble", "dew"} <= {p["branch"] for p in points}
        for point in points:
            assert (
                0 < point["temperature_K"] < math.inf
                and 0 < point["pressure_bara"] < math.inf
            )
            assert abs(point["temperature_K"] - 273.15 - point["temperature_C"]) < 1e-7
        print("Phase envelope points", len(points))

        base = {
            "components": GAS,
            "temperature_C": 35,
            "pressure_bara": 75.0,
            "model": "SRK",
        }
        hydrate = await call(
            "runFlowAssurance",
            flowAssuranceJson=json.dumps(
                {
                    **base,
                    "components": {"methane": 0.9, "water": 0.1},
                    "analysis": "hydrateRiskMap",
                }
            ),
        )
        assert hydrate["unknownPointCount"] == 0 and hydrate["totalPoints"] == 1
        h = hydrate["profile"][0]
        margin = 35 - h["hydrateTemperature_C"]
        assert h["pressure_bara"] == 75 and h["actualTemperature_C"] == 35
        assert abs(margin - h["subcooling_C"]) < 1e-7
        print("Methane/water T operating minus T hydrate (K)", margin)

        pipe = {
            "length_m": 5000.0,
            "diameter_m": 0.3,
            "elevation_m": 30.0,
            "numberOfIncrements": 20,
        }
        for solver in ("beggsBrill", "twoFluid"):
            data = await call(
                "runPipeline",
                pipelineJson=json.dumps(
                    {
                        **base,
                        "solver": solver,
                        "flowRate": {"value": 100000, "unit": "kg/hr"},
                        "pipe": pipe,
                    }
                ),
            )
            if solver == "twoFluid":
                profile = data["profile"]
                pos = profile["positionM"]
                assert len(pos) == len(profile["liquidHoldup"]) == 20
                assert all(0 <= v <= 1 for v in profile["liquidHoldup"])
                assert all(abs(x - (i + 0.5) * 250) < 1e-6 for i, x in enumerate(pos))
                volume = (
                    math.pi
                    * pipe["diameter_m"] ** 2
                    / 4
                    * 250
                    * sum(profile["liquidHoldup"])
                )
                assert math.isclose(volume, data["liquidInventoryM3"], rel_tol=1e-6)
                inlet, outlet, drop = (
                    data[k]
                    for k in (
                        "inletPressureBara",
                        "outletPressureBara",
                        "pressureDropBar",
                    )
                )
                print("Two-fluid simulation time (s)", data["simulationTimeSeconds"])
            else:
                inlet, outlet, drop = (
                    data[k]
                    for k in (
                        "inletPressure_bara",
                        "outletPressure_bara",
                        "pressureDrop_bara",
                    )
                )
                assert data["length_m"] == 5000 and data["diameter_m"] == 0.3
            assert (
                inlet == 75 and 0 < outlet < inlet and abs(inlet - outlet - drop) < 1e-7
            )
            print(solver, "outlet (bara)", outlet)
    return results


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        with ZipFile(ROOT / "dist/neqsim.zip") as archive:
            archive.extractall(tmp)
        result = asyncio.run(study(Path(tmp) / "skills/neqsim/scripts"))
        if len(sys.argv) > 1:
            with Path(sys.argv[1]).open("x", encoding="utf-8") as f:
                json.dump(result, f, indent=2, allow_nan=False)
