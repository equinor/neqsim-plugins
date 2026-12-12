"""Replay the separation model shipped in the plugin."""

import json
import sys
from pathlib import Path
from importlib.metadata import version

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "plugins/neqsim/skills/neqsim/scripts"
    ),
)
from separation_train import FEED, run_case


def screen():
    rows = [run_case(x) for x in (8, 12, 16)]
    for r in rows:
        if not (
            abs(r["mass_residual_kg_h"]) < 1e-3
            and abs(r["energy_residual_kW"]) < 1e-3
            and all(abs(x) < 1e-6 for x in r["component_residual_mol_s"].values())
            and r["shaft_kW"] > 0
            and r["cooling_signed_kW"] < 0
            and r["recycle_kg_h"] > 0
        ):
            raise ValueError("Failed train balance or missing duty")
        r["feasible"] = r["shaft_kW"] <= 750 and r["recycle_kg_h"] <= 1000
    feasible = [r for r in rows if r["feasible"]]
    if not feasible:
        raise ValueError("No feasible candidate")
    return {
        "engine": version("neqsim"),
        "model": "SRK",
        "feed_mole_fractions": FEED,
        "feed_kg_h": 100000,
        "feed_temperature_C": 50,
        "hp_bara": 60,
        "lp_bara": 2,
        "isentropic_efficiency": 0.75,
        "intercooler_C": 25,
        "shaft_limit_kW": 750,
        "recycle_limit_kg_h": 1000,
        "selected_mp_bara": max(feasible, key=lambda row: row["liquid_kg_h"])[
            "mp_bara"
        ],
        "cases": rows,
    }


def report(study):
    lines = [
        "# Three-stage separation screening",
        "",
        f'NeqSim {study["engine"]} with SRK. Synthetic feed at 60 bara and 50 °C, 100,000 kg/h. '
        "The LP separator runs at 2 bara. Both boosters use 75% isentropic efficiency. "
        "The MP cooler outlet is 25 °C. No water, pressure losses in piping or product quality constraints are modelled.",
        "",
        "~~~mermaid",
        "flowchart TD",
        "  F[Feed] --> H[HP separator]",
        "  H -->|Liquid via valve| M[MP separator]",
        "  M -->|Liquid via valve| L[LP separator]",
        "  L -->|Gas| C[LP booster]",
        "  C --> T[MP mixer and cooler]",
        "  M -->|Gas| T",
        "  T --> K[Knockout drum]",
        "  K -->|Condensate| M",
        "  K -->|Gas| B[MP booster]",
        "  B --> E[Export mixer]",
        "  H -->|Gas| E",
        "  L --> O[Liquid product]",
        "~~~",
        "",
        "| MP bara | Liquid kg/h | Gas kg/h | Shaft kW | Recycle kg/h | Cooling kW removed | Feasible |",
        "|---:|---:|---:|---:|---:|---:|:---|",
    ]
    for r in study["cases"]:
        lines.append(
            f'| {r["mp_bara"]} | {r["liquid_kg_h"]:.1f} | {r["gas_kg_h"]:.1f} | {r["shaft_kW"]:.1f} | {r["recycle_kg_h"]:.1f} | {-r["cooling_signed_kW"]:.1f} | {r["feasible"]} |'
        )
    lines.extend(
        [
            "",
            f'Best feasible tested pressure for liquid recovery is {study["selected_mp_bara"]} bara. '
            "The illustrative bounds are 750 kW shaft power and 1,000 kg/h condensate recycle. "
            "Only three points were considered. External balance residuals are recorded in the JSON. "
            "Independent measurements and equipment limits are needed for a design decision.",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    import sys
    from pathlib import Path

    study = screen()
    if study["selected_mp_bara"] != 12:
        raise ValueError("Review changed screening result")
    try:
        run_case(12, max_iterations=1)
    except RuntimeError as exc:
        if "failed to converge" not in str(exc):
            raise
    else:
        raise AssertionError("An incomplete recycle was accepted")
    if len(sys.argv) > 1:
        output = Path(sys.argv[1])
        output.mkdir(parents=True, exist_ok=False)
        (output / "study.json").write_text(
            json.dumps(study, indent=2, allow_nan=False), encoding="utf-8"
        )
        (output / "study.md").write_text(report(study), encoding="utf-8")
    print(report(study))
