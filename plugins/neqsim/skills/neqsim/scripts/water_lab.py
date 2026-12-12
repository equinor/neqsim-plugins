"""Run the public wet-gas lab and save a machine-readable replay and worked answer."""

import argparse
import json
import math
from pathlib import Path
import sys

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))


def check(result):
    """Check this specific two-phase case before interpreting water content."""
    phases = {p["phase"]: p for p in result["phases"]}
    if len(result["phases"]) != 2 or set(phases) != {"gas", "aqueous"}:
        raise ValueError("Expected gas and aqueous phases for the lab")
    feed = result["feed_mole_fraction"]
    if feed != {"methane": 0.9, "water": 0.1} or result["pressure_bara"] != 40:
        raise ValueError("Unexpected input basis")
    errors, deviations = {}, {}
    for component, z in feed.items():
        recovered = math.fsum(
            p["mole_fraction"] * p["composition"][component] for p in phases.values()
        )
        errors[component] = recovered - z
        # At common pressure the pressure factor cancels in f_g / f_aq.
        activities = [
            p["composition"][component] * p["fugacity_coefficients"][component]
            for p in phases.values()
        ]
        if not all(math.isfinite(a) and a > 0 for a in activities):
            raise ValueError("Non-positive or non-finite fugacity")
        deviations[component] = abs(activities[0] - activities[1]) / max(activities)
        if not abs(errors[component]) <= 1e-8 or deviations[component] > 1e-5:
            raise ValueError(f"Closure or fugacity mismatch for {component}")
    return {
        "component_residual_mol_per_mol_feed": errors,
        "relative_fugacity_mismatch": deviations,
        "gas_water_ppm_mol_wet": 1e6 * phases["gas"]["composition"]["water"],
    }


def study():
    from flash import methane_water_flash

    results = []
    for c in (20, 25, 30):
        case = methane_water_flash(273.15 + c)
        results.append({**case, **check(case), "temperature_C": c})
    values = [r["gas_water_ppm_mol_wet"] for r in results]
    if not values[0] < values[1] < values[2]:
        raise ValueError("Unexpected water trend for this case")
    return results


def write_lab(folder, results):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "results.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    lines = [
        "# Wet gas at 40 bara",
        "",
        "NeqSim "
        + results[0]["neqsim_python_version"]
        + " via Python/JPype, SRK-CPA (Statoil), rule 10. Feed is 90 mol% methane and 10 mol% water.",
        "",
        "| °C | Gas water, wet molar ppm | Gas mole fraction | Max absolute component residual (mol/mol) |",
        "|---:|---:|---:|---:|",
    ]
    for r in results:
        beta = next(p["mole_fraction"] for p in r["phases"] if p["phase"] == "gas")
        err = max(map(abs, r["component_residual_mol_per_mol_feed"].values()))
        lines.append(
            f'| {r["temperature_C"]} | {r["gas_water_ppm_mol_wet"]:.2f} | {beta:.8f} | {err:.2e} |'
        )
    p = results[0]["phases"]
    terms = " + ".join(
        f'{x["mole_fraction"]:.9f} × {x["composition"]["water"]:.9f}' for x in p
    )
    lines.extend(
        [
            "",
            f"Water balance at 20 °C on a one-mole basis: {terms} ≈ 0.100000 mol.",
            "",
            "At fixed pressure, heating raises the equilibrium vapor pressure of water. "
            "With liquid water still present, the gas takes up more water. "
            "The CPA calculation accounts for phase nonideality.",
            "",
            "Consistency checks use absolute component closure ≤ 1e-8 mol/mol and "
            "relative fugacity mismatch ≤ 1e-5. Independent experimental accuracy remains untested.",
        ]
    )
    (folder / "solution.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    values = [r["gas_water_ppm_mol_wet"] for r in results]
    scale = math.ceil(max(values) / 200) * 200
    points = [(90 + 190 * i, 270 - 200 * v / scale) for i, v in enumerate(values)]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 340">',
        '<rect width="560" height="340" fill="white"/>',
        '<g font-family="sans-serif" fill="#143248" text-anchor="middle">',
        '<text x="280" y="26">Gas water at 40 bara · wet molar ppm</text>',
        '<path d="M65 70 V270 H510" stroke="#143248" fill="none"/>',
        f'<text x="35" y="75">{scale}</text><text x="35" y="275">0</text>',
        '<polyline fill="none" stroke="#007772" stroke-width="3" points="'
        + " ".join(f"{x},{y}" for x, y in points)
        + '"/>',
    ]
    for (x, y), r in zip(points, results, strict=True):
        svg.extend(
            [
                f'<circle cx="{x}" cy="{y}" r="5" fill="#007772"/>',
                f'<text x="{x}" y="{y-14}">{r["gas_water_ppm_mol_wet"]:.1f}</text>',
                f'<text x="{x}" y="300">{r["temperature_C"]} °C</text>',
            ]
        )
    (folder / "water.svg").write_text("\n".join(svg + ["</g></svg>"]), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="new directory for the worked solution"
    )
    write_lab(parser.parse_args().output, study())
