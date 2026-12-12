"""Check CLI failure signaling without a server."""

import asyncio
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "plugins/neqsim-session/skills/neqsim-session/scripts"
    ),
)
from mcp_session import response_failed, java_environment
from mcp_stdio import engineering_failed
from unittest.mock import AsyncMock, patch
import local_first
from mcp_session import available_tools


class StatusTest(unittest.TestCase):
    def test_hosted_secrets_stay_out_of_local_server(self):
        with patch.dict(
            "os.environ", {"NEQSIM_HOSTED_TOKEN": "dummy", "NEQSIM_OFFLINE": "1"}
        ):
            env = java_environment()
            self.assertNotIn("NEQSIM_HOSTED_TOKEN", env)
            self.assertEqual(env["NEQSIM_OFFLINE"], "1")

    def test_sdk_repeated_cursor_stops_discovery(self):
        page = SimpleNamespace(tools=[], nextCursor="repeat")
        listing = AsyncMock(side_effect=[page, page])
        with self.assertRaisesRegex(RuntimeError, "Repeated MCP"):
            asyncio.run(available_tools(SimpleNamespace(list_tools=listing)))

    def test_no_direct_retry_after_restriction_or_invocation(self):
        with (
            patch("mcp_session.sdk_supported", return_value=False),
            patch("mcp_stdio.shutil.which", return_value="java"),
            patch("mcp_stdio.start") as start,
            patch.object(local_first, "direct_lab") as fallback,
        ):
            session = start.return_value.__enter__.return_value
            session.tools.return_value = {}
            with self.assertRaisesRegex(RuntimeError, "restricted"):
                asyncio.run(local_first.execute("runFlash", {}))
            session.request.assert_not_called()
            session.tools.return_value = {"runFlash": {}}
            session.request.return_value = {"isError": True}
            self.assertTrue(asyncio.run(local_first.execute("runFlash", {}))["failed"])
            start.return_value.__exit__.side_effect = TimeoutError("cleanup")
            with self.assertRaisesRegex(TimeoutError, "cleanup"):
                asyncio.run(local_first.execute("runFlash", {}))
            self.assertEqual(session.request.call_count, 2)
            fallback.assert_not_called()

    def test_untested_sdk_major_uses_bundled_client(self):
        # A host-preinstalled mcp 2.x broke open_session; it must not be selected.
        import mcp_session

        for installed, expected in (("1.29.0", True), ("1.30.1", True), ("2.3.0", False)):
            with patch("importlib.metadata.version", return_value=installed):
                self.assertEqual(mcp_session.sdk_supported(), expected)
        with (
            patch("mcp_session.sdk_supported", return_value=False),
            patch("mcp_session.open_session") as sdk,
            patch("mcp_stdio.call", return_value={"isError": False, "content": []}),
        ):
            result = asyncio.run(local_first.execute("runFlash", {}))
            self.assertEqual(result["route"], "local-stdio")
            sdk.assert_not_called()
        with patch("mcp_session.sdk_supported", return_value=False):
            with self.assertRaisesRegex(ImportError, "mcp_stdio.py"):
                asyncio.run(mcp_session.open_session().__aenter__())

    def test_entry_scripts_run_with_safe_path(self):
        # PYTHONSAFEPATH=1 removes the script directory from sys.path.
        scripts = Path(local_first.__file__).resolve().parent
        env = {**os.environ, "PYTHONSAFEPATH": "1"}
        env.pop("PYTHONPATH", None)
        for script in ("mcp_stdio.py", "local_first.py", "orchestrate.py", "water_lab.py"):
            with self.subTest(script=script):
                done = subprocess.run(
                    [sys.executable, str(scripts / script), "--help"],
                    env=env,
                    capture_output=True,
                    text=True,
                    cwd=Path(__file__).resolve().parent,
                )
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_batch_reuses_one_server(self):
        import io
        import mcp_stdio

        cases = [{"pressure": 200.0}, {"pressure": 250.0}]
        with (
            patch("mcp_stdio.shutil.which", return_value="java"),
            patch("mcp_stdio.start") as start,
            patch("sys.argv", ["mcp_stdio.py", "--batch", "runFlash"]),
            patch("sys.stdin", io.StringIO(json.dumps(cases))),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            session = start.return_value.__enter__.return_value
            session.tools.return_value = {"runFlash": {}}
            session.request.side_effect = [
                {"isError": False, "content": []},
                {"structuredContent": {"converged": False}},
            ]
            self.assertEqual(mcp_stdio.main(), 1)
            self.assertEqual(start.call_count, 1)
            self.assertEqual(len(out.getvalue().splitlines()), 2)
            sent = [c.args[1]["arguments"] for c in session.request.call_args_list]
            self.assertEqual(sent, cases)

    def test_envelopes(self):
        for payload in (
            {"status": "blocked"},
            {"converged": False},
            {"success": False},
            {"status": "approval_required"},
            {"status": "success", "provenance": {"converged": False}},
            {"status": "success", "qualityGate": {"verdict": "FAILED"}},
        ):
            with self.subTest(payload=payload):
                self.assertTrue(engineering_failed({"structuredContent": payload}))
                self.assertTrue(
                    engineering_failed(
                        {"content": [{"type": "text", "text": json.dumps(payload)}]}
                    )
                )
                text = SimpleNamespace(type="text", text=json.dumps(payload))
                self.assertTrue(
                    response_failed(SimpleNamespace(isError=False, content=[text]))
                )
                self.assertTrue(
                    response_failed(
                        SimpleNamespace(
                            isError=False, content=[], structuredContent=payload
                        )
                    )
                )
        self.assertTrue(response_failed(SimpleNamespace(isError=True)))
        self.assertFalse(
            response_failed(
                SimpleNamespace(
                    isError=False, content=[], structuredContent={"status": "success"}
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
