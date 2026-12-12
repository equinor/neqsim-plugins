"""Generate a self-contained printable screening report and vector flow schematic."""

import csv
from html import escape


def schematic():
    parts = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 390" role="img" aria-label="Two wells, three stages and condensate return">
    <defs><marker id="a" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#18685f"/></marker></defs>
    <rect width="920" height="390" fill="#f2f7f6" rx="10"/>
    <g fill="none" stroke="#18685f" stroke-width="2" marker-end="url(#a)">"""
    ]
    for path in [
        "M142 50 H162 V101 H187",
        "M142 150 H162 V101 H187",
        "M327 101 H358",
        "M498 101 H527",
        "M667 101 H701",
        "M428 126 V187",
        "M428 237 V303",
        "M498 328 H527",
        "M428 353 V372 H219",
        "M498 212 H527",
        "M597 303 V237",
        "M667 212 H701",
        "M771 187 V161 H597 V126",
        "M555 237 V265 H345 V212 H358",
        "M841 101 H899",
        "M771 76 V45 H898",
    ]:
        parts.append(f'<path d="{path}"/>')
    parts.append('</g><g font-family="Arial,sans-serif" text-anchor="middle">')
    for x, y, label, note in [
        (72, 50, "Well A", "Tubing + choke"),
        (72, 150, "Well B", "Tubing + choke"),
        (257, 101, "Header · 90 bara", "Flowline + riser"),
        (428, 101, "HP separator", "60 bara"),
        (428, 212, "MP separator", "8 / 12 / 16 bara"),
        (428, 328, "LP separator", "2 bara"),
        (597, 328, "LP booster", "To MP mixer"),
        (597, 212, "MP cooler", "25 °C + knockout"),
        (771, 212, "MP booster", "To 60 bara"),
        (597, 101, "Gas mixer", "HP + boosted gas"),
        (771, 101, "Export train", "100 bara + KO"),
    ]:
        parts.append(
            f'<rect x="{x-70}" y="{y-25}" width="140" height="50" rx="6" fill="#103952"/>'
            f'<text x="{x}" y="{y-3}" font-size="14" font-weight="bold" fill="white">{label}</text>'
            f'<text x="{x}" y="{y+14}" font-size="12" fill="#c1e7e2">{note}</text>'
        )
    for x, y, label in [
        (469, 159, "Letdown"),
        (469, 288, "Letdown"),
        (316, 360, "LP oil"),
        (491, 254, "Liquid recycle"),
        (868, 82, "10 km"),
        (862, 122, "Gas"),
        (682, 151, "Gas boost"),
        (833, 33, "Export liquid"),
    ]:
        parts.append(
            f'<text x="{x}" y="{y}" font-size="12" fill="#103952" >{label}</text>'
        )
    return "".join(parts + ["</g></svg>"])


def write_report(study, folder):
    diagram = schematic()
    (folder / "flow.svg").write_text(diagram, encoding="utf-8")
    head = """<!doctype html><meta charset="utf-8"><title>Reservoir to export | NeqSim</title>
    <style>@page{size:A4;margin:16mm}body{margin:0 auto;max-width:900px;color:#143249;font:15px/1.5 Arial,sans-serif}
    section{break-before:page;padding:24px 20px}section:first-of-type{break-before:auto}
    header{border-bottom:2px solid #148277;letter-spacing:1.5px;font-size:11px;padding-bottom:10px;color:#086b64;font-weight:bold}
    h1{font-size:32px;margin:14px 0 8px}h2{font-size:18px;color:#087466;margin:20px 0 6px}
    table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:6px;border-bottom:1px solid #d8e4e4}
    td:first-child,th:first-child{text-align:left}th{background:#e6f2f1}svg{display:block;width:100%}
    @media print{section{padding:0}body{font-size:13px}*{print-color-adjust:exact}}</style>"""
    limits = study["limits"]
    pages = [
        head,
        f"""<section><header>NEQSIM &nbsp; / &nbsp; CONCEPT SCREENING &nbsp; / &nbsp; 01</header>
    <h1>Reservoir to export</h1><p>Two producing wells feed a three-stage train. The screen selects the lowest shaft power among feasible intermediate pressures at each reservoir pressure.</p>
    {diagram}<p>The 5 km line and 120 m rise feed a choke to 60 bara. LP and MP gas combine after LP boosting. The export train separates condensate at 40 °C before the 10 km gas line. All pressures are absolute.</p>
    <h2>Operating limits</h2><p>Illustrative limits of {limits["kW"]:,.0f} kW shaft power, {limits["kg_h"]:,.0f} kg/h knockout return and at least 95 bara delivery. Only three MP set points were tested.</p>
    <h2>Calculation basis</h2><p>NeqSim {escape(study["engine"])} · SRK · 80 °C reservoir fluid. Fixed 160 bara bottomhole pressure, squared-pressure productivity indices of 2.6 and 2.1 × 10⁻⁵ MSm³/day/bar². Isothermal Beggs–Brill segments. The snapshots are independent. No water, decline forecast, equipment maps or sales specification checks.</p>
    <p>Feed mol% · {" · ".join(f"{escape(k)} {100*v:g}" for k,v in study["feed"].items())}</p></section>""",
    ]
    with (folder / "streams.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "reservoir_bara",
                "mp_bara",
                "stream",
                "kg_h",
                "bara",
                "degC",
                "enthalpy_kW",
            ]
            + [x + "_mol_s" for x in study["feed"]]
        )
        for i, s in enumerate(study["snapshots"], 2):
            best = s["selected_mp_bara"]
            conclusion = (
                f"Selected MP pressure · {best} bara"
                if best
                else "No feasible MP setting"
            )
            pages.append(
                f'<section><header>NEQSIM &nbsp; / &nbsp; RESERVOIR {s["reservoir_bara"]} BARA &nbsp; / &nbsp; 0{i}</header><h1>{conclusion}</h1><table><tr><th>MP bara</th><th>Power kW</th><th>Return kg/h</th><th>Delivery bara</th><th>Checks</th></tr>'
            )
            for r in s["cases"]:
                t = r["train"]
                reasons = (
                    ", ".join(
                        k.replace("_", " ")
                        for k, v in r["constraints"].items()
                        if not v
                    )
                    or "Pass"
                )
                pages.append(
                    f'<tr><td>{t["mp_bara"]}</td><td>{r["power_kW"]:,.1f}</td><td>{t["recycle_kg_h"]:,.1f}</td><td>{r["streams"]["Delivery"]["bara"]:.2f}</td><td>{reasons}</td></tr>'
                )
                for name, v in r["streams"].items():
                    writer.writerow(
                        [
                            s["reservoir_bara"],
                            t["mp_bara"],
                            name,
                            v["kg_h"],
                            v["bara"],
                            v["degC"],
                            v["enthalpy_kW"],
                        ]
                        + [v["mol_s"][k] for k in study["feed"]]
                    )
            pages.append("</table>")
            if best:
                row = next(r for r in s["cases"] if r["train"]["mp_bara"] == best)
                pages.append(
                    "<h2>Selected stream table</h2><table><tr><th>Stream</th><th>kg/h</th><th>bara</th><th>°C</th><th>Enthalpy kW</th></tr>"
                )
                for name, v in row["streams"].items():
                    pages.append(
                        f'<tr><td>{escape(name)}</td><td>{v["kg_h"]:,.1f}</td><td>{v["bara"]:.2f}</td><td>{v["degC"]:.1f}</td><td>{v["enthalpy_kW"]:,.1f}</td></tr>'
                    )
                pages.append("</table>")
            pages.append(
                f"""<h2>Maximum absolute residuals across the three cases</h2>
            <p>Mass {max(abs(r["mass_residual_kg_h"]) for r in s["cases"]):.2e} kg/h · component {max(abs(x) for r in s["cases"] for x in r["boundary_residual_mol_s"].values()):.2e} mol/s · host energy {max(abs(r["host_energy_residual_kW"]) for r in s["cases"]):.2e} kW.</p>
            <p>Material boundary from bottomholes to LP oil, export condensate and delivered gas. Energy boundary from HP feed to LP oil and export knockout outlets. Check field data and compressor limits before design use.</p></section>"""
            )
    (folder / "report.html").write_text("".join(pages), encoding="utf-8")
