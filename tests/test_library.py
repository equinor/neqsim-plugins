"""Offline checks of the process library: no Java, no network, no NeqSim run."""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/neqsim/skills/neqsim"


def load():
    spec = importlib.util.spec_from_file_location("library", SKILL / "scripts/library.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(SKILL / "scripts"))
    spec.loader.exec_module(module)
    return module


lib = load()


class ShippedLibraryTest(unittest.TestCase):
    def test_library_is_consistent(self):
        """Meta, index, drawings and every documented --set example are current."""
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(io.StringIO()) as out:
            lib.cmd_check(None)
        self.assertEqual(stop.exception.code, 0, out.getvalue())

    def test_every_shipped_case_has_a_drawing_or_a_steady_parent(self):
        for case in lib.discover(lib.SHIPPED):
            if case["kind"] == "steady":
                self.assertTrue(case["drawio"].exists(), case["name"])
                self.assertIn("<mxfile", case["drawio"].read_text(encoding="utf-8")[:200])

    def test_every_steady_case_has_a_drawing_review_and_blocking_defects_are_explained(self):
        for case in lib.discover(lib.SHIPPED):
            if case["kind"] != "steady":
                continue
            review = case["meta"].get("drawingReview")
            self.assertIsNotNone(review, case["name"])
            if review["blocking"]:
                self.assertTrue(case["meta"].get("drawingKnownIssues"), case["name"])

    def test_steady_and_dynamic_cases_both_ship(self):
        kinds = {c["kind"] for c in lib.discover(("core",))}
        self.assertEqual(kinds, {"steady", "dynamic"})

    def test_cases_cover_several_fluid_models(self):
        models = {lib.fluid_model(lib.load_process(c)) for c in lib.discover(("core",))}
        self.assertTrue({"SRK", "PR", "CPA"} <= models, models)

    def test_shared_layers_hold_only_public_cases(self):
        for case in lib.discover(lib.SHIPPED):
            self.assertEqual(case["meta"].get("classification", "public"), "public")


class EditingTest(unittest.TestCase):
    def setUp(self):
        self.process = lib.load_process(lib.find("two-stage-separation"))

    def test_set_replaces_number_and_keeps_unit(self):
        changed = lib.apply_sets(self.process, ["LP valve.outletPressure=8"])
        valve = next(u for u in changed["process"] if u["name"] == "LP valve")
        self.assertEqual(valve["properties"]["outletPressure"], [8.0, "bara"])

    def test_set_with_unit_and_original_untouched(self):
        changed = lib.apply_sets(self.process, ["feed.flowRate=80000:kg/hr"])
        before = next(u for u in self.process["process"] if u["name"] == "feed")
        after = next(u for u in changed["process"] if u["name"] == "feed")
        self.assertEqual(after["properties"]["flowRate"], [80000.0, "kg/hr"])
        self.assertEqual(before["properties"]["flowRate"], [100000.0, "kg/hr"])

    def test_unknown_unit_names_the_choices(self):
        with self.assertRaises(SystemExit) as stop:
            lib.apply_sets(self.process, ["Nope.x=1"])
        self.assertIn("LP valve", str(stop.exception))

    def test_bad_set_text(self):
        for text in ("nonsense", "a=b", "x.y=notanumber"):
            with self.assertRaises(SystemExit):
                lib.parse_set(text)

    def test_names(self):
        lib.check_name("my-export-train-2")
        for bad in ("", "My Case", "a_b", "x/y"):
            with self.assertRaises(SystemExit):
                lib.check_name(bad)


class QualityReadingTest(unittest.TestCase):
    def test_success_status_alone_is_not_a_pass(self):
        """3.32.0 can say success with a failed gate (valve pressure rise)."""
        summary = lib.gate(
            {
                "status": "success",
                "qualityGate": {"verdict": "failed"},
                "validation": {"valid": False, "issues": [{"code": "VALVE_PRESSURE_RISE"}]},
            }
        )
        self.assertFalse(lib.passed(summary))
        self.assertEqual(summary["issues"], ["VALVE_PRESSURE_RISE"])

    def test_clean_result_passes(self):
        summary = lib.gate({"status": "success", "qualityGate": {"verdict": "passed"}, "validation": {"valid": True}})
        self.assertTrue(lib.passed(summary))

    def test_trend_check_flags_runaway_pressure_and_saturation(self):
        data = {
            "transmitters": {
                "PT-IP": {"unit": "bara", "values": [18.0, 40.0, 137.0]},
                "PT-HP": {"unit": "bara", "values": [55.0, 54.0, 54.5]},
                "LT-IP": {"unit": "fraction", "values": [0.5, 0.7, 0.9]},
                "ASC-LP-PV": {"unit": "fraction", "values": [0.1, -0.2, 0.4]},
            },
            "controllerOutput": {"LIC-IP": [100.0] * 10, "LIC-HP": [50.0] * 10},
        }
        notes = " ".join(lib.trend_check(data))
        self.assertIn("PT-IP", notes)
        self.assertIn("LIC-IP", notes)
        self.assertNotIn("PT-HP", notes)
        self.assertNotIn("LIC-HP", notes)
        self.assertNotIn("ASC-LP", notes)  # a surge margin is not a level
        self.assertNotIn("LT-IP", notes)


class UserLayerTest(unittest.TestCase):
    def test_user_case_is_found_before_core_and_stays_out_of_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["NEQSIM_LIBRARY_USER"] = tmp
            try:
                process = lib.load_process(lib.find("two-stage-separation"))
                lib.store(
                    "two-stage-separation",
                    process,
                    {"title": "mine", "description": "d", "kind": "steady", "status": "user", "tags": ["x"]},
                    tmp,
                )
                self.assertEqual(lib.find("two-stage-separation")["layer"], "user")
                self.assertTrue(str(tmp) not in str(SKILL))
            finally:
                del os.environ["NEQSIM_LIBRARY_USER"]


class KeepUserModelsTest(unittest.TestCase):
    """A private model must not be replaced without a request, because there is no older version of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for patch in (
            mock.patch.dict(os.environ, {"NEQSIM_LIBRARY_USER": str(self.folder)}),
            mock.patch.object(lib, "draw", return_value=None),
            mock.patch.object(lib, "validate_case_json", side_effect=self.validate),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.runs = 0

    def validate(self, _process):
        self.runs += 1
        return True, {}

    def call(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lib.main(list(arguments))
        return out.getvalue()

    def refused(self, *arguments):
        with self.assertRaises(SystemExit) as stop:
            self.call(*arguments)
        return str(stop.exception)

    def test_save_does_not_replace_a_model(self):
        self.call("save", "two-stage-separation", "--as", "my-model", "--no-run")
        first = (self.folder / "my-model.json").read_bytes()
        message = self.refused("save", "gas-compression-export", "--as", "my-model", "--no-run")
        self.assertIn("--replace", message)
        self.assertEqual((self.folder / "my-model.json").read_bytes(), first)
        self.refused("save", "gas-compression-export", "--as", "my-model", "--force")
        self.assertEqual(self.runs, 0, "the name is checked before NeqSim runs")
        self.call("save", "gas-compression-export", "--as", "my-model", "--no-run", "--replace")
        self.assertNotEqual((self.folder / "my-model.json").read_bytes(), first)

    def test_add_does_not_replace_a_model(self):
        process = lib.load_process(lib.find("two-stage-separation"))
        steady = self.folder.parent / f"{self.folder.name}-steady.json"
        dynamic = self.folder.parent / f"{self.folder.name}-dynamic.json"
        self.addCleanup(steady.unlink)
        self.addCleanup(dynamic.unlink)
        steady.write_text(json.dumps(process), encoding="utf-8")
        dynamic.write_text(json.dumps({"processJson": process, "duration_seconds": 60}), encoding="utf-8")

        self.call("add", str(steady), "--name", "train-process")
        self.assertIn("train-process", self.refused("add", str(steady), "--name", "train-process"))
        # A dynamic case also stores its steady part as NAME-process.
        self.assertIn("train-process", self.refused("add", str(dynamic), "--name", "train"))
        self.assertFalse((self.folder / "train.dynamic.json").exists())
        self.call("add", str(dynamic), "--name", "train", "--replace")
        self.assertIn("'train'", self.refused("add", str(dynamic), "--name", "train"))

    def test_unreadable_files_give_a_short_message(self):
        self.assertIn("Cannot read", self.refused("add", str(self.folder / "missing.json"), "--name", "a"))
        broken = self.folder / "broken.txt"
        broken.write_text('{"fluid": {},\n "process": [}', encoding="utf-8")
        self.assertIn("line 2", self.refused("add", str(broken), "--name", "a"))

    def test_name_of_a_shipped_case_is_told(self):
        text = self.call("save", "two-stage-separation", "--as", "gas-compression-export", "--no-run")
        self.assertIn("hides the shipped case", text)


class PreviewTest(unittest.TestCase):
    """The process picture the chat shows: offline checks, no Java and no network."""

    def setUp(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        import pfd_preview
        self.pfd = pfd_preview

    def test_preview_uses_the_pinned_neqsim_revision(self):
        sources = json.loads((SKILL / "references/sources.json").read_text(encoding="utf-8"))
        self.assertEqual(self.pfd.pinned_revision(), sources["neqsim"])

    def test_dynamic_wrapper_is_skipped_without_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            files, notes = self.pfd.preview({"processJson": {}}, tmp, "x")
        self.assertEqual((files, notes), ([], []))

    def test_offline_without_cache_says_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = {k: os.environ.get(k) for k in ("NEQSIM_OFFLINE", "NEQSIM_PLUGIN_CACHE", "NEQSIM_DEVTOOLS")}
            os.environ.update(NEQSIM_OFFLINE="1", NEQSIM_PLUGIN_CACHE=tmp)
            os.environ.pop("NEQSIM_DEVTOOLS", None)
            try:
                root, message = self.pfd.find_devtools()
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertIsNone(root)
        self.assertIn("NEQSIM_OFFLINE", message)

    def test_preview_can_be_turned_off(self):
        calls = []
        original = lib.show_preview
        lib.show_preview = lambda *a: calls.append(a)
        os.environ["NEQSIM_PREVIEW"] = "0"
        try:
            lib.draw({"fluid": {}, "process": []}, "x", "t", tempfile.gettempdir(), quiet=False)
        finally:
            del os.environ["NEQSIM_PREVIEW"]
            lib.show_preview = original
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
