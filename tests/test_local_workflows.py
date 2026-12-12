"""Check offline behavior, MCP routing, role selection and the installed field example."""

import asyncio
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with ZipFile(ROOT / "dist/neqsim.zip") as bundle:
            bundle.extractall(root)
        skill = root / "skills/neqsim"
        scripts = skill / "scripts"
        sys.path.insert(0, str(scripts))
        import local_first
        import orchestrate
        import mcp_session

        flash = json.loads((skill / "references/methane-water.json").read_text())
        assert (asyncio.run(local_first.execute("runFlash", flash)))[
            "route"
        ] == "local-stdio"
        with patch.dict(
            os.environ,
            {
                "NEQSIM_OFFLINE": "1",
                "NEQSIM_MCP_CACHE": str(root / "empty"),
                "NEQSIM_MCP_JAR": "",
                "NEQSIM_REQUIRE_MCP": "0",
                "NEQSIM_HOSTED_URL": "https://unreachable.invalid/mcp",
            },
        ), patch.object(mcp_session, "urlopen") as download:
            result = asyncio.run(local_first.execute("runFlash", flash))
            assert (
                result["route"] == "local-jpype"
                and result["result"]["pressure_bara"] == 40
            )
            # Exercise the same cold-cache path without the Python SDK.
            with patch("importlib.util.find_spec", return_value=None):
                direct = asyncio.run(local_first.execute("runFlash", flash))
                assert direct["route"] == "local-jpype"
                assert direct["checks"] == result["checks"]
                try:
                    asyncio.run(local_first.execute("runFlash", flash, allow_lab=False))
                except RuntimeError as exc:
                    assert "No remote retry" in str(exc)
                else:
                    raise AssertionError("MCP-only execution fell back")
            download.assert_not_called()
            for tool, args in [
                ("runProcess", {}),
                ("runFlash", {**flash, "eos": "PR"}),
            ]:
                try:
                    asyncio.run(local_first.execute(tool, args))
                except (RuntimeError, ValueError):
                    continue
                raise AssertionError("A different case was silently executed")
        assert [r["id"] for r in orchestrate.plan("phase flash")] == ["pvt-agent"]
        roles = orchestrate.plan("reservoir to export pressure optimization and report")
        assert len(roles) == 5 and len(roles[-1]["requires"]) == 4
        assert all(len(s["revision"]) == 40 for r in roles for s in r["skills"])
        out = root / "study"
        subprocess.run(
            [sys.executable, scripts / "orchestrate.py", "--field", out], check=True
        )
        study = json.loads((out / "case.json").read_text())
        assert study["preflight"]["route"] == "local-stdio"
        assert [x["selected_mp_bara"] for x in study["snapshots"]] == [12, 12]
        assert (
            study["snapshots"][0]["cases"][0]["streams"]["HP feed"]["kg_h"]
            > study["snapshots"][1]["cases"][0]["streams"]["HP feed"]["kg_h"]
        )
        assert orchestrate.choose(study["snapshots"][0]["cases"], 1, 1) is None
        with (out / "streams.csv").open() as stream:
            assert len(list(csv.DictReader(stream))) == 72
        ElementTree.parse(out / "flow.svg")
        assert (out / "report.html").read_text(encoding="utf-8").count("<section>") == 3
        print("Local routing, workflow and field report checks passed")


if __name__ == "__main__":
    main()
