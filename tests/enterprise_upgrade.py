"""Install, upgrade, reject a mismatched lock, and roll back a synthetic private mapper."""

import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples/enterprise"))
from package import create


def main():
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        with ZipFile(ROOT / "dist/neqsim.zip") as public:
            public.extractall(directory / "public")
        public = directory / "public/skills/neqsim"
        sys.path.insert(0, str(public / "scripts"))
        from flash import methane_water_flash

        for number in ("1.0.0", "1.1.0"):
            create(directory / number, number)
        original = {"CH4_pct": 90, "H2O_pct": 10, "kPa_abs": 4000, "degC": 25}
        updated = {"CH4_pct": 90, "H2O_pct": 10, "bara": 40, "degC": 25}
        expected = methane_water_flash(298.15)
        active = directory / "active"
        for release in ("1.0.0", "1.1.0", "1.0.0"):
            source = directory / release / "plugins/north-study/skills/feed-mapper"
            config = json.loads((source / "extension.json").read_text())
            spec = importlib.util.spec_from_file_location(
                "candidate", source / "study.py"
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            def run(manifest, record):
                return module.run(
                    manifest,
                    public / "references",
                    "fictional-north",
                    {"study", "release-report"},
                    record,
                    methane_water_flash,
                )

            assert run(config, original)["result"] == expected
            if release == "1.1.0":
                assert run(config, updated)["result"] == expected
            else:
                try:
                    run(config, updated)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Legacy mapper accepted unknown units")
            candidate = directory / "next"
            candidate.write_text(release)
            candidate.replace(active)
            try:
                run({**config, "engine": "unsupported"}, original)
            except ValueError:
                assert active.read_text() == release
            else:
                raise AssertionError("Incompatible engine accepted")
        assert active.read_text() == "1.0.0"
        print("Fictional mapper 1.0 → 1.1 → 1.0 passed")


if __name__ == "__main__":
    main()
