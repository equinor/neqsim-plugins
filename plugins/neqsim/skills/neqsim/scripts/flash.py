"""Run a methane–water TP flash in the current Python process with NeqSim's JVM."""

import json
import math
from importlib.metadata import version

from neqsim import jneqsim


def methane_water_flash(temperature_k=293.15):
    pressure_bara = 40.0
    feed = {"methane": 0.9, "water": 0.1}
    mixture = jneqsim.thermo.system.SystemSrkCPAstatoil(temperature_k, pressure_bara)
    for component, amount in feed.items():
        mixture.addComponent(component, amount)
    mixture.setMixingRule(10)
    mixture.setMultiPhaseCheck(True)
    jneqsim.thermodynamicoperations.ThermodynamicOperations(mixture).TPflash()
    mixture.init(1)

    phases = []
    for index in range(mixture.getNumberOfPhases()):
        phase = mixture.getPhase(index)
        phases.append(
            {
                "phase": str(phase.getPhaseTypeName()),
                "mole_fraction": phase.getBeta(),
                "composition": {name: phase.getComponent(name).getx() for name in feed},
                "fugacity_coefficients": {
                    name: phase.getComponent(name).getFugacityCoefficient()
                    for name in feed
                },
            }
        )

    def within(value, expected):
        return math.isclose(value, expected, rel_tol=0, abs_tol=1e-8)

    for phase in phases:
        values = [phase["mole_fraction"], *phase["composition"].values()]
        if not all(0 <= value <= 1 for value in values):
            raise ValueError("Invalid phase fraction or composition")
        if not within(sum(phase["composition"].values()), 1):
            raise ValueError("Phase composition does not sum to one")
    if not within(sum(p["mole_fraction"] for p in phases), 1):
        raise ValueError("Phase fractions do not sum to one")
    for name, amount in feed.items():
        recovered = sum(p["mole_fraction"] * p["composition"][name] for p in phases)
        if not within(recovered, amount):
            raise ValueError(f"Component balance failed for {name}")
    return {
        "neqsim_python_version": version("neqsim"),
        "eos": "SRK-CPA (Statoil)",
        "mixing_rule": 10,
        "temperature_K": temperature_k,
        "pressure_bara": pressure_bara,
        "feed_mole_fraction": feed,
        "phases": phases,
    }


if __name__ == "__main__":
    print(json.dumps(methane_water_flash(), indent=2, allow_nan=False))
