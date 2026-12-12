"""Offline history contract tests; no JVM, network or LLM required."""
import importlib.util
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "plugins/neqsim/skills/neqsim/scripts/engineering_history.py"
spec = importlib.util.spec_from_file_location("history", MODULE)
history = importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.sqlite"
        with history.connect(self.path, initialize=True) as db:
            self.study = history.create_study(db, {
                "title": "Synthetic separation", "objective": "Reduce energy",
                "classification": "private", "design_basis": {}, "constraints": {},
            })

    def test_plugin_directory_rejected_before_creation(self):
        with self.assertRaisesRegex(ValueError, "outside the plugin"):
            with history.connect(MODULE.parents[3] / "nested" / "study", initialize=True):
                self.fail("opened a history database in the plugin")

    def test_reopen_search_and_export(self):
        with history.connect(self.path) as db:
            candidate = history.append_event(db, self.study, {
                "kind": "candidate", "status": "proposed", "summary": "Low pressure",
            })
            simulation = history.append_event(db, self.study, {
                "kind": "simulation", "status": "failed", "summary": "Recycle",
                "candidate_id": candidate, "inputs": {"pressure_bara": 10},
                "provenance": {"engine_version": "test", "execution_route": "test",
                               "model": "SRK"},
                "failure": "nonconvergence",
            })
            history.append_event(db, self.study, {
                "kind": "validation", "status": "completed", "summary": "Checked",
                "simulation_id": simulation, "checks": {"converged": False},
            })
        with history.connect(self.path) as db:
            self.assertEqual(len(history.search(db, "recycle")), 1)
            self.assertEqual(history.search(db, "%"), [])
            exported = history.export_study(db, self.study)
            self.assertEqual(len(exported["events"]), 3)
            self.assertEqual(exported["study"]["document"]["classification"], "private")
            self.assertEqual(exported["events"][1]["document"]["status"], "failed")

    def test_reject_incomplete_and_cross_study_records(self):
        with history.connect(self.path) as db:
            with self.assertRaises(ValueError):
                history.append_event(db, self.study, {
                    "kind": "simulation", "status": "completed", "summary": "fake",
                    "inputs": {},
                })
            with self.assertRaises(ValueError):
                history.append_event(db, self.study, {
                    "kind": "candidate", "status": "proposed", "summary": "bad",
                    "value": float("nan"),
                })
            with self.assertRaises(ValueError):
                history.append_event(db, self.study, {
                    "kind": "simulation", "status": "not_run", "summary": "bad ref",
                    "inputs": {}, "candidate_id": "unknown",
                })
            self.assertEqual(history.export_study(db, self.study)["events"], [])

    def test_detect_corruption(self):
        with history.connect(self.path) as db:
            with db:
                db.execute("UPDATE studies SET document='{}' WHERE id=?", (self.study,))
            with self.assertRaisesRegex(ValueError, "integrity"):
                history.export_study(db, self.study)

    def test_missing_db_not_created(self):
        missing = self.path.parent / "absent.sqlite"
        with self.assertRaises(sqlite3.Error):
            with history.connect(missing):
                pass
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
