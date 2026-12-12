"""Synthetic pressure snapshots with NeqSim well inflow, gathering, separation and export."""

import math
from pathlib import Path
import sys

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from separation_train import FEED, eq, vector, train, enthalpy, jneqsim


def snapshot(stream):
    return {
        "kg_h": stream.getFlowRate("kg/hr"),
        "bara": stream.getPressure("bara"),
        "degC": stream.getTemperature("C"),
        "enthalpy_kW": enthalpy(stream),
        "mol_s": dict(zip(FEED, vector(stream), strict=True)),
    }


def line(tag, feed, length, elevation, diameter):
    pipe = eq.pipeline.PipeBeggsAndBrills(tag, feed)
    pipe.setLength(float(length))
    pipe.setDiameter(float(diameter))
    pipe.setElevation(float(elevation))
    pipe.setNumberOfIncrements(12)
    pipe.setRunIsothermal(True)
    pipe.run()
    outlet = pipe.getOutletStream()
    if not 0 < outlet.getPressure() <= feed.getPressure():
        raise ValueError("Invalid pressure across " + tag)
    return outlet


def choke(tag, stream, pressure):
    if stream.getPressure() < pressure:
        raise ValueError("Insufficient pressure at " + tag)
    valve = eq.valve.ThrottlingValve(tag, stream)
    valve.setOutletPressure(float(pressure))
    valve.run()
    return valve.getOutletStream()


def gather(pressure):
    headers = eq.mixer.Mixer("Gathering header")
    streams = {}
    for tag, pi in (("A", 0.000026), ("B", 0.000021)):
        fluid = jneqsim.thermo.system.SystemSrkEos(353.15, float(pressure))
        for name, x in FEED.items():
            fluid.addComponent(name, x)
        fluid.setMixingRule(2)
        reservoir = eq.stream.Stream("Reservoir " + tag, fluid)
        reservoir.setFlowRate(1.0, "MSm3/day")
        reservoir.run()
        well = eq.reservoir.WellFlow("Well " + tag)
        well.setInletStream(reservoir)
        well.setWellProductionIndex(pi)
        well.setOutletPressure(160.0, "bara")
        well.solveFlowFromOutletPressure(True)
        well.run()
        bh = well.getOutletStream()
        if not math.isclose(
            bh.getFlowRate("MSm3/day"), pi * (pressure**2 - 160**2), rel_tol=1e-6
        ):
            raise ValueError("Well inflow mismatch")
        wh = line("Tubing " + tag, bh, 1500, 1200, 0.15)
        headers.addStream(choke("Choke " + tag, wh, 90))
        streams[tag + " bottomhole"] = snapshot(bh)
        streams[tag + " wellhead"] = snapshot(wh)
    headers.run()
    mixed = headers.getOutletStream()
    arrival = line("Flowline", mixed, 5000, 0, 0.25)
    riser = line("Riser", arrival, 150, 120, 0.25)
    inlet = choke("HP inlet", riser, 60)
    streams.update(
        {
            "Header": snapshot(mixed),
            "Riser base": snapshot(arrival),
            "Host": snapshot(riser),
            "HP feed": snapshot(inlet),
        }
    )
    return inlet, streams


def export(inlet, streams, mp):
    result, gas, oil = train(inlet, mp)
    c = eq.compressor.Compressor("Sales booster", gas)
    c.setOutletPressure(100.0)
    c.setIsentropicEfficiency(0.78)
    c.run()
    cooler = eq.heatexchanger.Cooler("Aftercooler", c.getOutletStream())
    cooler.setOutTemperature(313.15)
    cooler.run()
    drum = eq.separator.Separator("Export knockout", cooler.getOutletStream())
    drum.run()
    delivery = line("Export line", drum.getGasOutStream(), 10000, 0, 0.30)
    liquid = drum.getLiquidOutStream()
    streams = {
        **streams,
        "LP oil": snapshot(oil),
        "Recombined gas": snapshot(gas),
        "Export liquid": snapshot(liquid),
        "Delivery": snapshot(delivery),
    }
    inputs = [streams[k + " bottomhole"] for k in ("A", "B")]
    outputs = [streams[k] for k in ("LP oil", "Export liquid", "Delivery")]
    mass = sum(x["kg_h"] for x in inputs) - sum(x["kg_h"] for x in outputs)
    balance = {
        k: sum(x["mol_s"][k] for x in inputs) - sum(x["mol_s"][k] for x in outputs)
        for k in FEED
    }
    work = c.getPower("kW")
    heat = cooler.getDuty("kW")
    energy = (
        enthalpy(inlet)
        + result["shaft_kW"]
        + result["cooling_signed_kW"]
        + work
        + heat
        - enthalpy(oil)
        - enthalpy(liquid)
        - enthalpy(drum.getGasOutStream())
    )
    if not (
        abs(mass) < 1e-3
        and all(abs(x) < 1e-6 for x in balance.values())
        and abs(energy) < 1e-3
        and work > 0
    ):
        raise ValueError(f"Field closure failed {mass}, {balance}, {energy}")
    return dict(
        train=result,
        streams=streams,
        export_power_kW=work,
        export_cooling_kW=heat,
        power_kW=work + result["shaft_kW"],
        mass_residual_kg_h=mass,
        boundary_residual_mol_s=balance,
        host_energy_residual_kW=energy,
    )
