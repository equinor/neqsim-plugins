"""Route a request to the pinned NeqSim agents and skills to read before calculating.

Run this first for any study or calculation that is more than a single flash or
property lookup. It prints the matching agent(s), the skills they require and the
command that prints each pinned file. It reads the catalog in this package only
and needs no network. A match is a candidate: skip one that does not fit and say why.
"""

import argparse
import json
import math
from pathlib import Path
import re
import shlex
import sys

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import orchestrate
import workflow_receipt
from workflow_registry import CORE, Registry

REFS = Path(__file__).resolve().parents[1] / "references"
STOP = set(
    "a an and are as at be by can do for from how i in into is it me my of on or "
    "please should that the this to use using want what we with would you your "
    "calculation calculate simulation simulate run make check help need does get much "
    "many long when out our there some any new right about per than then these".split()
)
# Words that users write, and the words that the catalog has for the same subject.
SYNONYMS = (
    (r"\b(?:relief|safety) valves?\b|\bpsvs?\b", "relief psv"),
    (r"\bblow(?:ing|s)?[ -]?downs?\b|\bdepressuri[sz]", "blowdown depressurization"),
    (r"\bcorro(?:de|des|ding|sive)\b", "corrosion"),
    (r"\b(?:costs?|capex|investment)\b", "capex equipment cost estimation"),
    (r"\b(?:profitab\w*|npv|cash flow|dollars? per barrel)\b", "economics"),
    (r"\b(?:amines?|mea|mdea|sour gas|sweeten\w*)\b", "acid gas treating"),
    (r"\bdistill\w*\b", "distillation design"),
    (r"\bliquef\w*\b|\bmixed refrigerant\b", "liquefaction lng"),
    (r"\bcompressor.*\bsurg|\bsurg.*\bcompressor", "antisurge"),
    (r"\bpressure surge\b|\bvalve closes? (?:fast|quickly)\b", "water hammer"),
)
# A match counts as good when it has such a word in its name, or two in its description.
RARE_SHARE = 0.08


def origin(repo):
    return "core" if repo == CORE else "community"


def stems(text):
    """Get the beginnings of the words in a text, without words that say nothing."""
    found = []
    for word in re.findall(r"[a-z0-9]+", text.casefold()):
        if word in STOP or len(word) < 3:
            continue
        stem = word[:5] if len(word) > 5 else word
        if stem not in found:
            found.append(stem)
    return found


def search(registry, request, top):
    """Rank pinned workflows. A word that few workflows have counts more than a common one.

    Returns the best rows as (repository, kind, name, good, named). `good` tells that the
    match has rare words, and not only words such as gas or pressure. `named` tells that
    a rare word is in the name, so that the workflow is about that subject.
    """
    # "Natural" says nothing here, but few descriptions have it. A trace component is not the subject.
    request = re.sub(r"\bnatural gas\b", "gas", request, flags=re.IGNORECASE)
    request = re.sub(r"\btraces? (?:of )?\w+", "", request, flags=re.IGNORECASE)
    terms = stems(request)
    for pattern, words in SYNONYMS:
        if re.search(pattern, request, re.IGNORECASE):
            terms += [stem for stem in stems(words) if stem not in terms]
    entries = []
    for (repo, kind, name), row in registry.index.items():
        meta = registry.metadata.get(repo + "/" + row["path"], {})
        if meta.get("missing_required_skills"):
            continue
        ident = " " + name.casefold().replace("-", " ")
        text = " " + " ".join(re.findall(r"[a-z0-9]+", str(meta.get("description", "")).casefold()))
        entries.append((repo, kind, name, ident, text))
    weights = {}
    for term in terms:
        share = sum(" " + term in ident + text for *_, ident, text in entries) / len(entries)
        if share:
            weights[term] = (math.log(1 / share), share <= RARE_SHARE)
    scored = []
    for repo, kind, name, ident, text in entries:
        score, rare_words, words, named = 0.0, 0, 0, False
        for term, (weight, rare) in weights.items():
            if " " + term in ident:
                score += 3 * weight
                rare_words += 2 * rare
                named |= rare
                words += 1
            elif " " + term in text:
                score += weight
                rare_words += rare
                words += 1
        if score:
            good = rare_words > 1 and (words > 1 or len(weights) == 1)
            scored.append((score + (1 if kind == "agent" else 0), repo, kind, name, good, named and good))
    scored.sort(key=lambda item: (-item[0], item[2] != "agent", item[3]))
    best = {}
    for _, repo, kind, name, good, named in scored:
        best.setdefault(name, (repo, kind, name, good, named))
    return list(best.values())[:top]


def route(request, top=5):
    """Return the basis, the workflows with the role `selected` or `candidate`, and whether one fits."""
    registry = Registry(REFS)
    selected = []
    try:
        plan = orchestrate.plan(request, REFS)
        mode = "study plan"
        for step in plan:
            repo = step["source"].partition("/")[0]
            resolved = registry.resolve(repo, "agent", step["id"], step["revision"])
            # The planner can add request-specific prerequisites, such as the
            # core envelope skill, beyond an agent's static catalog entries.
            resolved["required_skills"] = [
                registry.resolve(skill["source"].partition("/")[0], "skill",
                                 skill["id"], skill["revision"])["workflow"]
                for skill in step["skills"]
            ]
            selected.append((resolved, step, "selected"))
    except orchestrate.NoStudyIntent:
        mode = "catalog search"
    known = {row["id"] for resolved, _, _ in selected
             for row in [resolved["workflow"], *resolved["required_skills"]]}
    found = search(registry, request, top)
    fits = bool(selected) or any(row[3] for row in found)
    # The planner knows few subjects and decides on wide words such as separator.
    # The best catalog match is read too, unless the plan has it or has an agent among the best three.
    planned = {resolved["workflow"]["id"] for resolved, _, _ in selected}
    read_best = bool(found) and (
        mode == "catalog search"
        or (found[0][4] and found[0][2] not in known
            and not any(row[2] in planned for row in found[:3])))
    for number, (repo, kind, name, *_) in enumerate(found):
        if name not in known:
            role = "selected" if number == 0 and read_best else "candidate"
            selected.append((registry.resolve(repo, kind, name), None, role))
    return mode, selected, fits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", help="the user's request, in their words")
    parser.add_argument("--top", type=int, default=5, help="candidates in a catalog search")
    recording = parser.add_mutually_exclusive_group()
    recording.add_argument("--receipt", default=workflow_receipt.DEFAULT_NAME,
                           help="receipt file to write (default %(default)s)")
    recording.add_argument("--no-receipt", action="store_true")
    recording.add_argument("--check-receipt", metavar="FILE",
                           help="compare public pack reads to the current route offline, without writing")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()
    try:
        mode, selected, fits = route(args.request, args.top)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    rows, out = [], []
    # Read the steps of the study plan and the best catalog match. The others are
    # listed, so that a poor match is visible.
    for resolved, step, role in selected:
        root = {**resolved["workflow"]}
        if role == "selected":
            rows.append((root, "selected"))
            rows.extend((skill, "required") for skill in resolved["required_skills"])
        else:
            rows.append((root, "candidate"))
        out.append({
            "id": root["id"], "kind": root["kind"], "source": origin(root["repo"]),
            "revision": root["revision"], "url": root["url"], "role": role,
            "required_skills": [
                {"id": s["id"], "kind": s["kind"], "source": origin(s["repo"]), "url": s["url"]}
                for s in resolved["required_skills"]
            ],
            "handoff": step["handoff"] if step else None,
            "intake": step.get("intake") if step else None,
        })
    if not out:
        print("No pinned workflow matches. Search the upstream code or ask for the method reference.",
              file=sys.stderr)
        sys.exit(1)
    if args.check_receipt is not None:
        try:
            receipt = workflow_receipt.load(args.check_receipt, Registry(REFS))
            count = workflow_receipt.check_pack(receipt, args.request, mode, rows, REFS)
        except (OSError, ValueError, KeyError) as exc:
            parser.error(str(exc))
        print(json.dumps({"route": mode, "matched_pack_reads": count, "executed": False}))
        return
    if not args.no_receipt:
        workflow_receipt.write_route(args.receipt, args.request, mode, rows)
    if args.json:
        print(json.dumps({"route": mode, "good_match": fits, "workflows": out}, indent=2))
        return
    print(f"Route for: {args.request}\nBasis: {mode}"
          + (" (candidates, not a decision)" if mode == "catalog search" else ""))
    if not fits:
        print("No good match: the workflows below share only common words with the request. "
              "Skip them if they do not fit, and say that no pinned workflow covers the subject.")
    for item in out:
        mark = " (candidate)" if item["role"] == "candidate" else ""
        print(f"\n{item['kind']} {item['id']} [{item['source']}] @ {item['revision'][:7]}{mark}\n  {item['url']}")
        if item["handoff"]:
            print(f"  handoff: {item['handoff']}")
        if item["required_skills"] and item["role"] == "selected":
            print("  requires: " + ", ".join(s["id"] for s in item["required_skills"]))
    print("\nRead these before running the calculation (use the host's file or web tool if the command cannot fetch):")
    target = "--no-receipt" if args.no_receipt else "--receipt=" + shlex.quote(args.receipt)
    seen = set()
    for resolved, _, role in selected:
        if role == "candidate":
            continue
        for row in [*resolved["required_skills"], resolved["workflow"]]:
            key = (row["repo"], row["kind"], row["id"])
            if key not in seen:
                seen.add(key)
                print(f"  python scripts/catalog.py --read {row['id']} --kind {row['kind']} --source {origin(row['repo'])} {target}")
    if any(role == "candidate" for *_, role in selected):
        print("The candidates are not for reading now. Read one if it fits the request better.")
    if not args.no_receipt:
        print(f"\nReceipt: {args.receipt} (updated by --read). Name the workflows you used and the ones you skipped in your answer.")


if __name__ == "__main__":
    main()
