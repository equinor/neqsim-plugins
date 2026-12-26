"""Browse, run, change, save and contribute NeqSim process cases from a library.

A case is a NeqSim process definition (`fluid` plus ordered `process`) kept as a
plain JSON file with a small `.meta.json` next to it. Every command that selects,
runs, changes or saves a case writes a draw.io drawing of the *current* JSON, made
by NeqSim's own `DrawioPfdExporter`, and a PNG/SVG of the process flow sheet from
NeqSim's `process-report` (`pfd_preview.py`) that a chat can show, so the process is
always in view.

    python scripts/library.py                      # list every case
    python scripts/library.py show NAME            # description, parameters, drawing
    python scripts/library.py run NAME             # run it and write the drawing
    python scripts/library.py run NAME --set "HP.separatorLength=7"
    python scripts/library.py save NAME --as MY_NAME --set "Feed.flowRate=80000:kg/hr"
    python scripts/library.py add my_process.json  # validate, store and draw your own
    python scripts/library.py share MY_NAME        # prepare a pull request

Layers, searched in this order: user (private, outside git), community, core,
experimental. The user layer is `$NEQSIM_LIBRARY_USER` or `~/.neqsim-library`.

Engineering stays in NeqSim: calculations run through the NeqSim MCP tools and the
drawing comes from NeqSim's exporter. This script only finds, edits and stores the
JSON. The trend check on dynamic runs is TEMPORARY: it covers the NeqSim 3.32.0 gap
where `runDynamic` can report `passed` for results that are not physical. Remove it
when NeqSim checks this itself.
"""

import argparse
import copy
import datetime
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SKILL = Path(__file__).resolve().parents[1]
LIB = SKILL / "library"
SHIPPED = ("core", "community", "experimental")
LAYERS = ("user",) + ("community", "core", "experimental")
RELEASE = "3.32.0"
META_KEYS = ("title", "description", "kind", "status", "tags", "classification")


def user_root():
    return Path(os.environ.get("NEQSIM_LIBRARY_USER") or Path.home() / ".neqsim-library")


def layer_root(layer):
    return user_root() if layer == "user" else LIB / layer


def sha(path_or_obj):
    if isinstance(path_or_obj, Path):
        data = path_or_obj.read_bytes()
    else:
        data = json.dumps(path_or_obj, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- discovery


def discover(layers=LAYERS):
    cases = []
    for layer in layers:
        root = layer_root(layer)
        if not root.is_dir():
            continue
        for meta_path in sorted(root.rglob("*.meta.json")):
            meta = read_json(meta_path)
            name = meta_path.name[: -len(".meta.json")]
            folder = meta_path.parent
            kind = meta.get("kind", "steady")
            main = folder / (name + (".dynamic.json" if kind == "dynamic" else ".json"))
            cases.append(
                {
                    "name": name,
                    "layer": layer,
                    "folder": folder,
                    "meta": meta,
                    "kind": kind,
                    "file": main,
                    "drawio": folder / (name + ".drawio"),
                    "meta_path": meta_path,
                }
            )
    return cases


def find(name, layer=None):
    for case in discover((layer,) if layer else LAYERS):
        if case["name"] == name:
            return case
    known = ", ".join(sorted({c["name"] for c in discover()}))
    raise SystemExit(f"No case named '{name}'. Cases: {known}")


def load_process(case):
    """The steady process definition of a case (the one a dynamic case refers to)."""
    data = read_json(case["file"])
    if case["kind"] != "dynamic":
        return data
    return load_process(find(data["process"]))


def fluid_model(process):
    return (process.get("fluid") or {}).get("model", "?")


def unit_types(process):
    return [(u.get("name"), u.get("type")) for u in process.get("process", [])]


# ---------------------------------------------------------------- editing


def parse_set(text):
    """'Unit.property=value[:unit]'  ->  (unit, property, value, unit_or_None)."""
    if "=" not in text:
        raise SystemExit(f"--set needs UNIT.property=value[:unit], got '{text}'")
    left, _, right = text.rpartition("=")
    target, _, prop = left.rpartition(".")
    if not target or not prop:
        raise SystemExit(f"--set needs UNIT.property=value[:unit], got '{text}'")
    value, _, unit = right.partition(":")
    try:
        number = float(value)
    except ValueError:
        raise SystemExit(f"--set value must be a number, got '{value}'")
    return target.strip(), prop.strip(), number, (unit.strip() or None)


def apply_sets(process, sets):
    """Change numbers in a copy of the process JSON. No engineering is done here."""
    process = copy.deepcopy(process)
    for text in sets or []:
        target, prop, number, unit = parse_set(text)
        if target == "fluid":
            process["fluid"][prop] = number
            continue
        units = {u.get("name"): u for u in process.get("process", [])}
        if target not in units:
            raise SystemExit(
                f"No unit '{target}'. Units: {', '.join(sorted(map(str, units)))}"
            )
        props = units[target].setdefault("properties", {})
        old = props.get(prop)
        if isinstance(old, list) and old:
            props[prop] = [number, unit or (old[1] if len(old) > 1 else None)]
            if props[prop][1] is None:
                props[prop] = [number]
        elif unit:
            props[prop] = [number, unit]
        else:
            props[prop] = number
    return process


# ---------------------------------------------------------------- NeqSim access


def mcp_session(timeout):
    import mcp_stdio

    java = shutil.which("java")
    if not java:
        raise SystemExit("Java 21+ is needed. Run: python scripts/mcp_stdio.py --doctor")
    session = mcp_stdio.start(java)
    session.timeout = timeout
    return mcp_stdio, session


def mcp_call(mcp_stdio, session, tool, arguments):
    reply = mcp_stdio.invoke(session, tool, arguments)
    text = reply["content"][0]["text"]
    try:
        return json.loads(text)
    except ValueError:
        return {"status": "error", "message": text}


def gate(response):
    quality = (response.get("qualityGate") or {}).get("verdict")
    validation = response.get("validation") or {}
    issues = [
        (i.get("code") if isinstance(i, dict) else str(i))
        for i in (validation.get("issues") or [])
    ]
    return {
        "status": response.get("status"),
        "gate": quality,
        "valid": validation.get("valid"),
        "issues": issues,
        "warnings": [str(w) for w in response.get("warnings") or []],
        "errors": [
            e.get("message", str(e)) if isinstance(e, dict) else str(e)
            for e in response.get("errors") or []
        ],
    }


def passed(summary):
    # Read the gate and the validation, not only `status` (3.32.0 gap, see CLAUDE.md).
    return (
        summary["status"] == "success"
        and summary["gate"] == "passed"
        and summary["valid"] is not False
        and not summary["issues"]
    )


def run_steady(process):
    work = copy.deepcopy(process)
    work.pop("includeOperatingReport", None)  # clashes with includeStreamSummary
    work["includeStreamSummary"] = True  # compact reply; avoids the ~20-unit trimming
    mcp_stdio, session = mcp_session(300)
    with session:
        session.tools()
        return mcp_call(mcp_stdio, session, "runProcess", {"processJson": work})


def run_dynamic(process, spec, timeout=1800):
    arguments = {
        "dynamicJson": {
            "processJson": process,
            "duration_seconds": spec["duration_seconds"],
            "timeStep_seconds": spec.get("timeStep_seconds", 1.0),
        }
    }
    if spec.get("boundarySchedule"):
        arguments["dynamicJson"]["boundarySchedule"] = spec["boundarySchedule"]
    mcp_stdio, session = mcp_session(timeout)
    with session:
        session.tools()
        return mcp_call(mcp_stdio, session, "runDynamic", arguments)


# TEMPORARY (NeqSim 3.32.0): `runDynamic` can report `passed` for results that are not
# physical. Flag large excursions so the user reads the trends. Remove when fixed upstream.
def trend_check(data):
    notes = []
    for tag, series in (data.get("transmitters") or {}).items():
        if not isinstance(series, dict):
            continue
        values = [v for v in series.get("values", []) if isinstance(v, (int, float))]
        if len(values) < 2:
            continue
        first, low, high = values[0], min(values), max(values)
        unit = series.get("unit", "")
        if tag.startswith("PT-") and unit == "bara" and first > 0 and (high > 1.5 * first or low < 0.5 * first):
            notes.append(
                f"{tag}: {first:.1f} -> range {low:.1f}..{high:.1f} bara "
                "(more than 50% from the start)"
            )
        if tag.startswith("LT-") and unit == "fraction" and (low < 0.05 or high > 0.95):
            notes.append(f"{tag}: level reaches {low:.2f}..{high:.2f}")
    for tag, series in (data.get("controllerOutput") or {}).items():
        values = [v for v in series if isinstance(v, (int, float))] if isinstance(series, list) else []
        if values and sum(v >= 99.9 or v <= 0.1 for v in values) > 0.5 * len(values):
            notes.append(f"{tag}: output saturated for most of the run")
    return notes


# ---------------------------------------------------------------- drawing


LAST_REVIEW = None


def drawing_title(meta, name):
    """The title block is short: use `drawingTitle` when the case title is long."""
    return meta.get("drawingTitle") or meta.get("title", name)


def make_drawing(process, path, title, name):
    """A draw.io PFD from the current JSON, by NeqSim's DrawioPfdExporter (Route A).

    Returns (path or None, [messages]). Needs the Python wheel: pip install neqsim==3.32.0
    """
    try:
        from jpype import JClass
        from neqsim import jneqsim
    except ImportError:
        return None, [
            "No drawing: install the NeqSim Python wheel with `pip install neqsim==3.32.0` "
            "(it supplies the Java library the drawing needs)."
        ]
    messages = []
    clean = {k: v for k, v in process.items() if k != "includeStreamSummary"}
    result = jneqsim.process.processmodel.JsonProcessBuilder().build(json.dumps(clean))
    if not result.isSuccess():
        return None, ["No drawing: NeqSim could not build the process: "
                      + "; ".join(str(e) for e in result.getErrors())]
    system = result.getProcessSystem()
    try:
        system.setName(name)
    except Exception:
        pass
    try:
        system.runUntilConverged(25)
    except Exception:
        system.run()
    exporter = (
        jneqsim.process.processmodel.diagram.DrawioPfdExporter(system)
        .setTitle(title)
        .setPlantName("NeqSim process library")
        .setDrawingNumber("LIB-" + "".join(w[:3] for w in name.upper().split("-"))[:14])
        .setRevision("A")
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    exporter.export(JClass("java.nio.file.Paths").get(str(path)))
    messages += [str(w) for w in exporter.getWarnings()]
    # NeqSim checks every sheet while it draws (label and line collisions, crossings) and repairs what it can.
    # Keep its verdict with the case so a reader sees what was left. The upstream `pfd-layout-review` agent
    # (neqsim pfd-check) is the second gate and is run by the maintainer, see library/README.md.
    global LAST_REVIEW
    LAST_REVIEW = {
        "neqsim": "3.32.0",
        "sheets": [str(q) for q in exporter.getQualityReport()],
        "blocking": bool(exporter.hasBlockingLayoutDefects()),
    }
    return Path(path), messages


def draw(process, case_name, title, out_dir, quiet=False):
    target = Path(out_dir) / (case_name + ".drawio")
    path, messages = make_drawing(process, target, title, case_name)
    if path:
        print(f"Drawing: {path}   (open in draw.io; a DRAFT, not a controlled drawing)")
    for message in messages:
        print(f"  note: {message}")
    if path and not quiet and os.environ.get("NEQSIM_PREVIEW", "1") != "0":
        show_preview(process, case_name, out_dir)
    return path


def show_preview(process, case_name, out_dir):
    """A PNG/SVG of the process flow sheet, so the chat can show the process at once.

    Made by NeqSim's process-report (see pfd_preview.py). Best effort: the draw.io file and
    the run do not depend on it. The agent must show every `Preview:` PNG to the user.
    """
    try:
        import pfd_preview
        files, notes = pfd_preview.preview(process, out_dir, case_name)
    except Exception as error:  # the preview never stops a run
        files, notes = [], [f"No preview: {error}"]
    for file in files:
        print(f"Preview: {file}")
    if any(f.suffix == ".png" for f in files):
        print("  SHOW the Preview PNG to the user now (SendUserFile, display render); "
              "send the .drawio as well. A DRAFT: the basis is not confirmed.")
    for note in notes:
        print(f"  note: {note}")


# ---------------------------------------------------------------- printing


def table(rows, header):
    widths = [max(len(str(r[i])) for r in rows + [header]) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip()
    print(line(header))
    print(line(["-" * w for w in widths]))
    for row in rows:
        print(line(row))


def describe(case):
    meta = case["meta"]
    process = load_process(case)
    print(f"{case['name']}   [{case['layer']}, {case['kind']}, {meta.get('status', '?')}]")
    print(f"  {meta.get('title', '')}")
    print(f"  {meta.get('description', '')}")
    print(f"  Fluid model {fluid_model(process)}; tags: {', '.join(meta.get('tags', []))}")
    if meta.get("notes"):
        for note in meta["notes"]:
            print(f"  Note: {note}")
    if meta.get("drawingKnownIssues"):
        print(f"  Drawing: {meta['drawingKnownIssues']}")
    units = unit_types(process)
    print("  Units: " + ", ".join(f"{n} ({t})" for n, t in units))
    if meta.get("parameters"):
        print("  Change with --set:")
        for p in meta["parameters"]:
            print(f"    --set \"{p['set']}\"   {p.get('description', '')}")
    validated = meta.get("validated") or {}
    if validated:
        print(
            f"  Tested: NeqSim {validated.get('neqsim')} on {validated.get('date')}, "
            f"gate {validated.get('gate')}. {validated.get('notes', '')}"
        )
    if case["layer"] == "user" or meta.get("classification") == "confidential":
        print(f"  Classification: {meta.get('classification', 'public')}")


def stream_table(response):
    report = ((response.get("data") or {}).get("operatingReport") or {}).get("streams") or {}
    rows = []
    for name, s in report.items():
        rows.append(
            (
                name,
                f"{s.get('temperature_K', float('nan')) - 273.15:.1f}",
                f"{s.get('pressure_bara', float('nan')):.2f}",
                f"{s.get('massFlow_kg_h', float('nan')):,.0f}",
                f"{s.get('vaporMoleFraction', float('nan')):.3f}",
            )
        )
    if rows:
        print()
        table(rows, ("Stream", "T [C]", "P [bara]", "Mass flow [kg/h]", "Vapour frac."))


# ---------------------------------------------------------------- commands


def cmd_list(args):
    cases = discover()
    if args.layer:
        cases = [c for c in cases if c["layer"] == args.layer]
    if args.kind:
        cases = [c for c in cases if c["kind"] == args.kind]
    for term in args.search or []:
        t = term.lower()
        cases = [
            c
            for c in cases
            if t in (c["name"] + c["meta"].get("description", "") + " ".join(c["meta"].get("tags", []))).lower()
        ]
    if args.json:
        print(json.dumps([entry(c) for c in cases], indent=2))
        return
    rows = [
        (c["name"], c["layer"], c["kind"], c["meta"].get("status", "?"),
         fluid_model(load_process(c)), c["meta"].get("title", ""))
        for c in cases
    ]
    table(rows, ("Name", "Layer", "Kind", "Status", "EoS", "Title"))
    print(f"\n{len(rows)} cases. `library.py show NAME` for details and the drawing; "
          "`library.py run NAME` to run it; `library.py add FILE` to add your own.")


def cmd_show(args):
    case = find(args.name)
    describe(case)
    if not args.no_diagram:
        draw(load_process(case), case["name"], drawing_title(case["meta"], case["name"]),
             args.out or Path("neqsim-library-out") / case["name"])


def cmd_run(args):
    case = find(args.name)
    base = load_process(case)
    process = apply_sets(base, args.set)
    changed = process != base
    out = Path(args.out or Path("neqsim-library-out") / case["name"])
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "process.json", process)
    describe(case)
    if changed:
        print(f"  Changed: {'; '.join(args.set)}   (the library file is not touched)")
    print()
    if case["kind"] == "dynamic":
        spec = read_json(case["file"])
        if args.duration:
            spec["duration_seconds"] = args.duration
        print(f"Running a dynamic case, {spec['duration_seconds']} s. This can take minutes.")
        response = run_dynamic(process, spec)
        summary = gate(response)
        data = response.get("data") or {}
        notes = trend_check(data) if data else []
        print_summary(summary)
        if notes:
            print("\nTREND CHECK, read before using this result (temporary check, NeqSim 3.32.0):")
            for n in notes:
                print(f"  - {n}")
        if data.get("highPressureTrip"):
            trip = data["highPressureTrip"]
            print(f"\nHigh-pressure trip demanded: {trip.get('demanded')}"
                  f" at {trip.get('tripTime_seconds')} s")
    else:
        response = run_steady(process)
        summary = gate(response)
        print_summary(summary)
        stream_table(response)
    write_json(out / "result.json", response)
    print(f"\nFiles in {out}: process.json (the case as run), result.json")
    if not args.no_diagram:
        draw(process, case["name"], drawing_title(case["meta"], case["name"]), out)
    if not passed(summary):
        raise SystemExit(2)


def print_summary(s):
    print(f"Result: status {s['status']}, quality gate {s['gate']}, valid {s['valid']}")
    for key in ("issues", "warnings", "errors"):
        for item in s[key]:
            print(f"  {key[:-1]}: {item}")


def ensure_user_layer():
    root = user_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def store(name, process, meta, folder, dynamic_spec=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / f"{name}.json", process)
    if dynamic_spec is not None:
        write_json(folder / f"{name}.dynamic.json", dynamic_spec)
    meta = dict(meta)
    meta["processSha256"] = sha(process)
    write_json(folder / f"{name}.meta.json", meta)


def check_name(name):
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in name):
        raise SystemExit("Use a name of lower-case letters, digits and hyphens, e.g. my-export-train")


def check_free(names, replace):
    """Stop before a private model is replaced, and tell when a name hides a shipped case."""
    own = {c["name"] for c in discover(("user",))}
    # Look at the files too, because a model without readable metadata is not in the list.
    taken = [n for n in names if n in own or any((user_root() / f"{n}{end}").exists() for end in (".json", ".dynamic.json"))]
    if taken and not replace:
        raise SystemExit(f"'{taken[0]}' is already in your private layer. Use --replace to replace it, "
                         "or choose another name.")
    for case in discover(SHIPPED):
        if case["name"] in names:
            print(f"Note: '{case['name']}' hides the shipped case of the same name in {case['layer']}. "
                  "`show` and `run` will use yours.")


def read_user_file(path):
    """Read a JSON file named by the user, with a short message when that fails."""
    try:
        return read_json(path)
    except OSError as error:
        raise SystemExit(f"Cannot read {path}: {error.strerror or error}") from None
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path} is not valid JSON: {error.msg} in line {error.lineno}, column {error.colno}.") from None
    except UnicodeDecodeError:
        raise SystemExit(f"{path} is not a text file in UTF-8.") from None


def validate_case_json(process):
    response = run_steady(process)
    summary = gate(response)
    print_summary(summary)
    return passed(summary), summary


def cmd_save(args):
    check_name(args.new_name)
    case = find(args.name)
    if case["kind"] == "dynamic":
        raise SystemExit("Save a steady case; make its dynamic variant with `add`.")
    process = apply_sets(load_process(case), args.set)
    check_free([args.new_name], args.replace)
    ok = True
    if not args.no_run:
        ok, summary = validate_case_json(process)
        if not ok and not args.force:
            raise SystemExit("The changed process did not pass. Fix it, or save anyway with --force.")
    meta = {k: case["meta"].get(k) for k in META_KEYS if case["meta"].get(k) is not None}
    meta.update(
        title=args.title or f"{case['meta'].get('title', case['name'])} (changed)",
        description=args.description or case["meta"].get("description", ""),
        status="user",
        derivedFrom=case["name"],
        changes=args.set or [],
        parameters=case["meta"].get("parameters", []),
        validated={"neqsim": RELEASE, "date": str(datetime.date.today()),
                   "gate": "passed" if ok else "not passed" if not args.no_run else "not run"},
        classification=args.classification or case["meta"].get("classification", "public"),
    )
    folder = ensure_user_layer()
    store(args.new_name, process, meta, folder)
    print(f"\nSaved '{args.new_name}' in {folder} (private, not in git).")
    path = draw(process, args.new_name, meta["title"], folder)
    if path:
        meta["drawioSha256"] = sha(path)
        write_json(folder / f"{args.new_name}.meta.json", {**meta, "processSha256": sha(process)})


def cmd_add(args):
    check_name(args.name)
    raw = read_user_file(args.file)
    dynamic = None
    if "processJson" in raw:  # an MCP argument file, possibly a dynamic specification
        wrapper, raw = raw, raw["processJson"]
        if "duration_seconds" in wrapper:
            dynamic = {k: wrapper[k] for k in ("duration_seconds", "timeStep_seconds", "boundarySchedule") if k in wrapper}
    if isinstance(raw, str):
        raw = json.loads(raw)
    if "duration_seconds" in raw and "processJson" in raw:
        dynamic = {k: raw[k] for k in ("duration_seconds", "timeStep_seconds", "boundarySchedule") if k in raw}
        raw = raw["processJson"]
    if "fluid" not in raw or "process" not in raw:
        raise SystemExit("The file must be a NeqSim process definition with `fluid` and `process`.")
    steady_name = args.name if dynamic is None else args.name + "-process"
    check_free(list(dict.fromkeys([args.name, steady_name])), args.replace)
    print(f"Checking '{args.name}' with NeqSim {RELEASE} ...")
    ok, summary = validate_case_json(raw)
    if not ok and not args.force:
        raise SystemExit("It did not pass the quality gate. Fix it, or add anyway with --force.")
    classification = args.classification
    meta = {
        "title": args.title or args.name,
        "description": args.description or "",
        "kind": "steady",
        "status": "user",
        "tags": [t for t in (args.tags or "").split(",") if t],
        "classification": classification,
        "author": args.author or os.environ.get("USER", ""),
        "validated": {"neqsim": RELEASE, "date": str(datetime.date.today()),
                      "gate": "passed" if ok else "not passed"},
    }
    folder = ensure_user_layer()
    store(steady_name, raw, meta, folder)
    if dynamic is not None:
        dyn_meta = dict(meta, kind="dynamic", title=meta["title"] + " (dynamic)")
        write_json(folder / f"{args.name}.dynamic.json", {"process": steady_name, **dynamic})
        write_json(folder / f"{args.name}.meta.json", dyn_meta)
    print(f"\nAdded '{args.name}' to {folder} (private, not in git).")
    path = draw(raw, steady_name, meta["title"], folder)
    if path:
        meta_path = folder / f"{steady_name}.meta.json"
        write_json(meta_path, {**read_json(meta_path), "drawioSha256": sha(path)})
    print(f"Run it:    python scripts/library.py run {args.name}")
    print(f"Share it:  python scripts/library.py share {args.name}")


def cmd_share(args):
    case = find(args.name, "user")
    if case["meta"].get("classification") == "confidential":
        raise SystemExit("This case is marked confidential. Change it to public only if the fluid and data may be shared.")
    if not (LIB / "community").is_dir() or ".git" not in [p.name for p in SKILL.parents[3].iterdir()]:
        print("This copy of the plugin is not a git checkout of your fork, so nothing is copied.")
        print("Clone your fork, then run this command from there.")
        return
    author = args.author or os.environ.get("USER", "me")
    target = LIB / "community" / author
    target.mkdir(parents=True, exist_ok=True)
    names = [case["name"]]
    if case["kind"] == "dynamic":
        names.append(read_json(case["file"])["process"])
    for n in names:
        for ext in (".json", ".dynamic.json", ".meta.json", ".drawio"):
            src = case["folder"] / (n + ext)
            if src.exists():
                shutil.copy2(src, target / src.name)
    cmd_index(argparse.Namespace())
    print(f"Copied to {target}. Next, in your fork:")
    print(f"  git checkout -b add-{case['name']}")
    print(f"  git add {target} {LIB / 'index.json'} {LIB / 'INDEX.md'}")
    print(f"  git commit -m 'Add process case {case['name']}' && git push -u origin HEAD")
    print("  Then open a pull request from your fork. CI checks the index and the drawing.")


def entry(c):
    meta, process = c["meta"], load_process(c)
    rel = lambda p: Path(p).relative_to(LIB).as_posix() if str(p).startswith(str(LIB)) else str(p)
    return {
        "name": c["name"], "layer": c["layer"], "kind": c["kind"],
        "status": meta.get("status"), "title": meta.get("title"),
        "description": meta.get("description"), "tags": meta.get("tags", []),
        "fluidModel": fluid_model(process), "units": len(process.get("process", [])),
        "file": rel(c["file"]), "drawing": rel(c["drawio"]) if c["drawio"].exists() else None,
        "parameters": [p["set"] for p in meta.get("parameters", [])],
    }


def build_index():
    cases = [c for c in discover(SHIPPED)]
    return {"release": RELEASE, "cases": [entry(c) for c in cases]}


def index_markdown(index):
    lines = [
        "# Process library index", "",
        "Generated by `scripts/library.py index`. Do not edit by hand.", "",
        "| Case | Layer | Kind | Status | EoS | Description |", "| --- | --- | --- | --- | --- | --- |",
    ]
    for c in index["cases"]:
        lines.append(f"| `{c['name']}` | {c['layer']} | {c['kind']} | {c['status']} | {c['fluidModel']} | {c['title']} |")
    return "\n".join(lines) + "\n"


def cmd_index(_args):
    index = build_index()
    write_json(LIB / "index.json", index)
    (LIB / "INDEX.md").write_text(index_markdown(index), encoding="utf-8")
    print(f"Wrote library/index.json and library/INDEX.md ({len(index['cases'])} cases).")


def cmd_diagrams(args):
    """Regenerate the committed drawings of the shipped cases (needs the Python wheel)."""
    for c in discover(SHIPPED):
        if c["kind"] != "steady":
            continue
        path = draw(load_process(c), c["name"], drawing_title(c["meta"], c["name"]), c["folder"])
        if path:
            meta = c["meta"]
            meta["processSha256"] = sha(load_process(c))
            meta["drawioFor"] = meta["processSha256"]
            if LAST_REVIEW:
                meta["drawingReview"] = LAST_REVIEW
            write_json(c["meta_path"], meta)
    cmd_index(args)


def cmd_check(_args):
    """Offline checks used by CI: metadata, index and drawings are current."""
    problems = []
    names = set()
    for c in discover(SHIPPED):
        n, meta = c["name"], c["meta"]
        if n in names:
            problems.append(f"{n}: duplicate name")
        names.add(n)
        for key in ("title", "description", "kind", "status", "tags"):
            if not meta.get(key):
                problems.append(f"{n}: meta lacks '{key}'")
        if not c["file"].exists():
            problems.append(f"{n}: file {c['file'].name} missing")
            continue
        try:
            process = load_process(c)
        except (SystemExit, KeyError):
            problems.append(f"{n}: cannot load the process it refers to")
            continue
        if c["kind"] == "steady":
            if meta.get("processSha256") != sha(process):
                problems.append(f"{n}: process changed since the meta was written; run `library.py diagrams`")
            if not c["drawio"].exists():
                problems.append(f"{n}: drawing missing; run `library.py diagrams`")
            elif meta.get("drawioFor") != sha(process):
                problems.append(f"{n}: drawing is older than the process; run `library.py diagrams`")
            review = meta.get("drawingReview")
            if not review:
                problems.append(f"{n}: no drawing review recorded; run `library.py diagrams`")
            elif review.get("blocking") and not meta.get("drawingKnownIssues"):
                problems.append(
                    f"{n}: NeqSim reports blocking layout defects in the drawing; fix the export or "
                    "describe them in `drawingKnownIssues`"
                )
        for param in meta.get("parameters", []):
            try:
                apply_sets(process, [param["set"]])
            except SystemExit as exc:
                problems.append(f"{n}: parameter '{param['set']}' does not apply: {exc}")
        if meta.get("classification", "public") != "public":
            problems.append(f"{n}: only public cases belong in the shared library")
    expected = build_index()
    if not (LIB / "index.json").exists() or read_json(LIB / "index.json") != expected:
        problems.append("index.json is out of date; run `library.py index`")
    for p in problems:
        print("PROBLEM:", p)
    print("Library OK." if not problems else f"{len(problems)} problem(s).")
    raise SystemExit(1 if problems else 0)


def cmd_validate(args):
    cases = [find(n) for n in args.names] if args.names else discover(SHIPPED if not args.user else LAYERS)
    failures = 0
    for c in cases:
        if c["kind"] == "dynamic" and not args.dynamic:
            print(f"{c['name']}: dynamic, skipped (use --dynamic)")
            continue
        print(f"== {c['name']}")
        process = load_process(c)
        if c["kind"] == "steady":
            ok, _ = validate_case_json(process)
        else:
            spec = read_json(c["file"])
            response = run_dynamic(process, spec)
            summary = gate(response)
            print_summary(summary)
            notes = trend_check(response.get("data") or {})
            for n in notes:
                print(f"  trend: {n}")
            ok = passed(summary)
        failures += not ok
    raise SystemExit(1 if failures else 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("list", help="list the cases (default)")
    p.add_argument("--layer", choices=LAYERS)
    p.add_argument("--kind", choices=("steady", "dynamic"))
    p.add_argument("--search", nargs="*", help="words in the name, description or tags")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="describe a case and write its drawing")
    p.add_argument("name"); p.add_argument("--out"); p.add_argument("--no-diagram", action="store_true")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("run", help="run a case; change numbers with --set")
    p.add_argument("name"); p.add_argument("--set", action="append", metavar="UNIT.prop=value[:unit]")
    p.add_argument("--out"); p.add_argument("--no-diagram", action="store_true")
    p.add_argument("--duration", type=float, help="dynamic cases: override the duration in seconds")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("save", help="save a changed copy of a case in your private layer")
    p.add_argument("name"); p.add_argument("--as", dest="new_name", required=True)
    p.add_argument("--set", action="append", metavar="UNIT.prop=value[:unit]")
    p.add_argument("--title"); p.add_argument("--description")
    p.add_argument("--classification", choices=("public", "confidential"))
    p.add_argument("--no-run", action="store_true")
    p.add_argument("--force", action="store_true", help="save also when the quality gate fails")
    p.add_argument("--replace", action="store_true", help="replace your own model with this name")
    p.set_defaults(func=cmd_save)

    p = sub.add_parser("add", help="validate and store your own process JSON, with a drawing")
    p.add_argument("file"); p.add_argument("--name", required=True)
    p.add_argument("--title"); p.add_argument("--description"); p.add_argument("--tags")
    p.add_argument("--author")
    p.add_argument("--force", action="store_true", help="add also when the quality gate fails")
    p.add_argument("--replace", action="store_true", help="replace your own model with this name")
    p.add_argument("--classification", choices=("public", "confidential"), default="confidential",
                   help="default confidential: fluids often come from real fields")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("share", help="copy a public user case into community/ for a pull request")
    p.add_argument("name"); p.add_argument("--author")
    p.set_defaults(func=cmd_share)

    p = sub.add_parser("validate", help="run cases through NeqSim and read the quality gate")
    p.add_argument("names", nargs="*"); p.add_argument("--dynamic", action="store_true")
    p.add_argument("--user", action="store_true")
    p.set_defaults(func=cmd_validate)

    sub.add_parser("check", help="offline checks for CI").set_defaults(func=cmd_check)
    sub.add_parser("index", help="rebuild index.json and INDEX.md").set_defaults(func=cmd_index)
    sub.add_parser("diagrams", help="regenerate the committed drawings").set_defaults(func=cmd_diagrams)

    args = parser.parse_args(argv)
    if not args.command:
        args = parser.parse_args(["list"])
    args.func(args)


if __name__ == "__main__":
    main()
