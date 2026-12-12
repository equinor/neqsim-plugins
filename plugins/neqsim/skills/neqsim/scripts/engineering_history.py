"""Local, explicit engineering history for portable NeqSim sessions.

This records evidence, not engineering approval. No network, code execution,
automatic collection, or automatic publication is performed by this module.
"""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import uuid

SCHEMA = 1
KINDS = {"candidate", "simulation", "validation", "decision", "gap"}
STATUSES = {"proposed", "not_run", "failed", "completed", "rejected"}
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS studies (
    id TEXT PRIMARY KEY, created TEXT NOT NULL, document TEXT NOT NULL,
    digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, study_id TEXT NOT NULL REFERENCES studies(id),
    created TEXT NOT NULL, kind TEXT NOT NULL, document TEXT NOT NULL,
    digest TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_study ON events(study_id, created, id);
"""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def digest(document):
    return hashlib.sha256(document.encode("utf-8")).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def nonempty(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(name + " must be a nonempty string")


def mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(name + " must be an object")


@contextmanager
def connect(path, initialize=False):
    path = Path(path).expanduser().resolve()
    # Installed layout is PLUGIN/skills/neqsim/scripts/this_file.
    plugin = Path(__file__).resolve().parents[3]
    if path.is_relative_to(plugin):
        raise ValueError("store history outside the plugin directory")
    if initialize:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
    else:
        connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
    with closing(connection) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if initialize and version == 0:
            if db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone():
                raise ValueError("refusing to initialize an unrelated database")
            with db:
                db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA_SQL
                                 + "\nPRAGMA user_version=1;\nCOMMIT;")
        elif version != SCHEMA:
            raise ValueError("unsupported history schema: " + str(version))
        yield db


def create_study(db, document):
    mapping(document, "study")
    for key in ("title", "objective", "classification"):
        nonempty(document.get(key), key)
    if document["classification"] not in ("public", "private"):
        raise ValueError("classification must be public or private")
    for key in ("design_basis", "constraints"):
        mapping(document.get(key), key)
    record = canonical(document)
    identifier = str(uuid.uuid4())
    with db:
        db.execute("INSERT INTO studies VALUES (?, ?, ?, ?)",
                   (identifier, now(), record, digest(record)))
    return identifier


def append_event(db, study_id, document):
    mapping(document, "event")
    kind = document.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("invalid event kind")
    status = document.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        raise ValueError("invalid event status")
    nonempty(document.get("summary"), "summary")
    if kind == "simulation":
        mapping(document.get("inputs"), "inputs")
        if status in ("completed", "failed"):
            provenance = document.get("provenance")
            mapping(provenance, "provenance")
            for key in ("engine_version", "execution_route", "model"):
                nonempty(provenance.get(key), key)
            if status == "completed":
                mapping(document.get("results"), "results")
            else:
                nonempty(document.get("failure"), "failure")
    if kind == "validation":
        mapping(document.get("checks"), "checks")
    if kind == "decision":
        nonempty(document.get("rationale"), "rationale")
    record = canonical(document)
    identifier = str(uuid.uuid4())
    with db:
        if db.execute("SELECT 1 FROM studies WHERE id=?", (study_id,)).fetchone() is None:
            raise ValueError("unknown study")
        for key in ("candidate_id", "simulation_id"):
            if key in document:
                expected = key.removesuffix("_id")
                ref = db.execute("SELECT kind FROM events WHERE id=? AND study_id=?",
                                 (document[key], study_id)).fetchone()
                if ref is None or ref["kind"] != expected:
                    raise ValueError("invalid same-study reference: " + key)
        db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
                   (identifier, study_id, now(), kind, record, digest(record)))
    return identifier


def unpack(row):
    result = dict(row)
    record = result["document"]
    if digest(record) != result["digest"]:
        raise ValueError("record integrity check failed: " + result["id"])
    result["document"] = json.loads(record)
    return result


def export_study(db, identifier):
    study = db.execute("SELECT * FROM studies WHERE id=?", (identifier,)).fetchone()
    if study is None:
        raise ValueError("unknown study")
    rows = db.execute("SELECT * FROM events WHERE study_id=? ORDER BY created, id",
                      (identifier,))
    return {"schema_version": SCHEMA, "study": unpack(study),
            "events": [unpack(row) for row in rows]}


def search(db, query, limit=20):
    # Exact substring rather than SQL wildcard matching; bound parameters only.
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    nonempty(query, "query")
    rows = db.execute("""
        SELECT s.* FROM studies s
        WHERE instr(lower(s.document), lower(?)) > 0
        OR EXISTS (SELECT 1 FROM events e WHERE e.study_id=s.id
                   AND instr(lower(e.document), lower(?)) > 0)
        ORDER BY s.created DESC, s.id LIMIT ?
    """, (query, query, limit))
    return [unpack(row) for row in rows]


def read_document(path):
    def reject_constant(value):
        raise ValueError("nonfinite JSON constant: " + value)
    with (sys.stdin if path == "-" else open(path, encoding="utf-8")) as stream:
        return json.load(stream, parse_constant=reject_constant)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="explicit project SQLite path")
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("init")
    create = subs.add_parser("create")
    create.add_argument("document", help="JSON file or - for stdin")
    append = subs.add_parser("append")
    append.add_argument("study_id")
    append.add_argument("document")
    find = subs.add_parser("search")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=20)
    export = subs.add_parser("export")
    export.add_argument("study_id")
    args = parser.parse_args()
    try:
        with connect(args.db, initialize=args.command == "init") as db:
            if args.command == "init":
                result = {"schema_version": SCHEMA}
            elif args.command == "create":
                result = {"study_id": create_study(db, read_document(args.document))}
            elif args.command == "append":
                result = {"event_id": append_event(
                    db, args.study_id, read_document(args.document))}
            elif args.command == "search":
                result = search(db, args.query, args.limit)
            else:
                result = export_study(db, args.study_id)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(2, "engineering history: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
