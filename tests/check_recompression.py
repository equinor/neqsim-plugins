"""Run the shipped three-stage example and its pressure and map limits via local MCP."""

import math
import sys
from pathlib import Path


def check_point(result, feed):
    report = result["operatingReport"]
    streams, equipment = report["streams"], report["equipment"]
    assert result["provenance"]["converged"]
    assert math.isclose(streams["Feed"]["massFlow_kg_h"], feed, abs_tol=1e-6)
    for stage, target in (("LP", 18.0), ("IP", 55.0)):
        name = stage + " compressor"
        machine = equipment[name]
        assert machine["chartActive"] and not machine["chartExtrapolated"], machine
        assert machine["distanceToSurge"] >= 0.1 and machine["power_kW"] > 0, machine
        pressure = streams[name + ".outlet"]["pressure_bara"]
        assert abs(pressure - target) < 0.01, (name, pressure)
        split = streams[stage + " split.split1"]["massFlow_kg_h"]
        returned = streams[stage + " recycle.outlet"]["massFlow_kg_h"]
        assert split > 0 and abs(split - returned) < 0.001, (stage, split, returned)
    assert abs(streams["Export.outlet"]["pressure_bara"] - 55.0) < 0.01

    # Count each external liquid outlet once. Internal recycles cancel.
    products = [streams[name] for name in (
        "Export.outlet", "Stabiliser flash.liquidOut", "LP suction scrubber.liquidOut",
        "LP KO.liquidOut", "IP KO.liquidOut",
    )]
    mass_error = sum(s["massFlow_kg_h"] for s in products) - feed

    def energy_kw(stream):
        return stream["specificEnthalpy_kJ_kg"] * stream["massFlow_kg_h"] / 3600

    heat = sum(equipment[name]["duty_kW"] for name in (
        "Reboiler", "LP aftercooler", "IP aftercooler",
    ))
    power = sum(equipment[name]["power_kW"] for name in ("LP compressor", "IP compressor"))
    error = sum(map(energy_kw, products)) - energy_kw(streams["Feed"]) - heat - power
    # Regression bounds for this fixture, allowing for recycle convergence.
    assert abs(mass_error) < feed * 1e-5, mass_error
    assert abs(error) < 0.01, error
    print(f"{feed:g} kg/h, {power:.3f} kW, residuals {mass_error:.5g} kg/h, {error:.5g} kW")


def main(scripts):
    sys.path.insert(0, str(scripts))
    import library

    case = library.find("three-stage-separation-recompression", layer="core")
    base = library.load_process(case)
    base.pop("includeOperatingReport")
    base["includeStreamSummary"] = True
    client, session = library.mcp_session(300)
    with session:
        assert "runProcess" in session.tools()

        def run(process):
            return library.mcp_call(client, session, "runProcess", {"processJson": process})

        for changes, feed in (
            ([], 47000),
            (["Feed.flowRate=45000:kg/hr"], 45000),
            (["Reboiler.outTemperature=343.15:K"], 47000),
        ):
            result = run(library.apply_sets(base, changes))
            summary = library.gate(result)
            assert library.passed(summary), (changes, summary)
            check_point(result, feed)

        # Reproduce the original fixed-speed shortfall and reject extrapolation
        # even when speed solving can deliver the requested pressures.
        high = library.apply_sets(base, ["Feed.flowRate=50000:kg/hr"])
        for solve, issue in ((False, "COMPRESSOR_PRESSURE_NOT_MET"), (True, "COMPRESSOR_OUTSIDE_MAP")):
            for unit in high["process"]:
                if unit["type"] == "Compressor":
                    unit["properties"]["solveSpeed"] = solve
            summary = library.gate(run(high))
            assert not library.passed(summary) and summary["issues"].count(issue) == 2, summary


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Qualification requires Python assertions")
    main(Path(sys.argv[1]))
