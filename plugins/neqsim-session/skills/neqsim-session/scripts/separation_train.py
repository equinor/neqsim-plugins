"""Synthetic dry hydrocarbon benchmark. All flow rates are steady state."""

from pathlib import Path
import sys

from neqsim import jneqsim

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

eq = jneqsim.process.equipment
from field_data import FEED


def vector(stream):
    fluid = stream.getFluid()
    return [fluid.getComponent(name).getNumberOfmoles() for name in FEED]


def enthalpy(stream):
    return stream.getFluid().getEnthalpy() / 1000.0


def run_case(mp, max_iterations=50):
    if not 2 < mp < 60:
        raise ValueError("Intermediate pressure must lie between LP and HP")
    fluid = jneqsim.thermo.system.SystemSrkEos(323.15, 60.0)
    for key, z in FEED.items():
        fluid.addComponent(key, z)
    fluid.setMixingRule(2)
    feed = eq.stream.Stream("Feed", fluid)
    feed.setFlowRate(100000.0, "kg/hr")
    feed.run()

    return train(feed, mp, max_iterations)[0]


def train(feed, mp, max_iterations=50):
    def separate(name, stream):
        sep = eq.separator.Separator(name, stream)
        sep.run()
        return sep.getGasOutStream(), sep.getLiquidOutStream()

    def valve(name, stream, pressure):
        v = eq.valve.ThrottlingValve(name, stream)
        v.setOutletPressure(float(pressure))
        v.run()
        return v.getOutletStream()

    def mix(name, a, b):
        m = eq.mixer.Mixer(name)
        m.addStream(a)
        m.addStream(b)
        m.run()
        return m.getOutletStream()

    def compress(name, stream, pressure):
        c = eq.compressor.Compressor(name, stream)
        c.setOutletPressure(float(pressure))
        c.setIsentropicEfficiency(0.75)
        c.run()
        return c.getOutletStream(), c.getPower("kW")

    hp_gas, hp_liq = separate("HP", feed)
    letdown = valve("HP-MP", hp_liq, mp)
    inlet = vector(feed)
    recycle = None
    for iteration in range(1, max_iterations + 1):
        mp_feed = letdown if recycle is None else mix("MP inlet", letdown, recycle)
        mp_gas, mp_liq = separate("MP", mp_feed)
        lp_gas, oil = separate("LP", valve("MP-LP", mp_liq, 2.0))
        lp_out, w1 = compress("LP booster", lp_gas, mp)
        cooler = eq.heatexchanger.Cooler("Intercooler", mix("MP gas", lp_out, mp_gas))
        cooler.setOutTemperature(298.15)
        cooler.run()
        dry_gas, condensate = separate("Knockout", cooler.getOutletStream())
        if recycle is not None:
            error = max(
                abs(a - b)
                for a, b in zip(vector(condensate), vector(recycle), strict=True)
            ) / sum(inlet)
            dh = abs(enthalpy(recycle) - enthalpy(condensate))
            if error < 1e-9 and dh < 1e-4:
                break
        recycle = condensate
    else:
        raise RuntimeError("Condensate recycle failed to converge")

    boosted, w2 = compress("MP booster", dry_gas, 60.0)
    gas = mix("Gas export", hp_gas, boosted)
    residual = {
        name: z - a - b
        for name, z, a, b in zip(FEED, inlet, vector(oil), vector(gas), strict=True)
    }
    power = w1 + w2
    duty = cooler.getDuty("kW")
    energy = enthalpy(feed) + power + duty - enthalpy(oil) - enthalpy(gas)
    mass = (
        feed.getFlowRate("kg/hr") - gas.getFlowRate("kg/hr") - oil.getFlowRate("kg/hr")
    )
    result = dict(
        mp_bara=mp,
        iterations=iteration,
        liquid_kg_h=oil.getFlowRate("kg/hr"),
        gas_kg_h=gas.getFlowRate("kg/hr"),
        recycle_kg_h=condensate.getFlowRate("kg/hr"),
        recycle_max_mol_fraction=error,
        recycle_delta_kW=dh,
        shaft_kW=power,
        cooling_signed_kW=duty,
        energy_residual_kW=energy,
        mass_residual_kg_h=mass,
        component_residual_mol_s=residual,
    )

    return result, gas, oil
