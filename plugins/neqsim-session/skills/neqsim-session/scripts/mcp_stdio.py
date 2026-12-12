"""Dependency-free CLI for the pinned NeqSim MCP stdio server (Python 3.10+)."""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp_session import (
    RELEASE,
    JAR_NAME,
    java_environment,
    payloads_failed,
    resolve_jar,
    sdk_supported,
    verified,
)


def client_version():
    # A host may install only the skill directory without plugin metadata.
    root = Path(__file__).resolve().parent.parent
    if root.parent.name == "skills":
        manifest = root.parent.parent / "plugin.json"
        if manifest.is_file():
            return json.loads(manifest.read_text(encoding="utf-8"))["version"]
    return "standalone"


def runtime_path():
    override = os.environ.get("NEQSIM_MCP_JAR")
    if override:
        return Path(override).expanduser(), True
    return (
        Path(os.environ.get("NEQSIM_MCP_CACHE", Path.home() / ".cache/neqsim-session"))
        / JAR_NAME,
        False,
    )


class StdioSession:
    def __init__(self, command, env=None, timeout=120):
        self.command, self.env, self.timeout = command, env, timeout
        self.messages = queue.Queue()
        self.seq = 0
        self.protocol = None

    def __enter__(self):
        self.proc = subprocess.Popen(
            self.command,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

        def read():
            try:
                for line in self.proc.stdout:
                    try:
                        self.messages.put(json.loads(line))
                    except ValueError:
                        print("Ignoring non-JSON server stdout", file=sys.stderr)
            finally:
                self.messages.put(None)

        threading.Thread(target=read, daemon=True).start()
        try:
            result = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "neqsim-session",
                        "version": client_version(),
                    },
                },
            )
            self.protocol = result.get("protocolVersion")
            if self.protocol not in {
                "2024-11-05",
                "2025-03-26",
                "2025-06-18",
                "2025-11-25",
            }:
                raise RuntimeError(f"Unsupported MCP protocol: {self.protocol}")
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.proc.stdout:
            self.proc.stdout.close()

    def send(self, payload):
        self.proc.stdin.write(json.dumps(payload, allow_nan=False) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.seq += 1
        ident = self.seq
        self.send(
            {"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}}
        )
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                msg = self.messages.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                raise TimeoutError(f"MCP request timed out: {method}") from None
            if msg is None:
                raise RuntimeError(f"MCP server closed stdout during {method}")
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:
                reply = {"jsonrpc": "2.0", "id": msg["id"]}
                if msg["method"] == "ping":
                    reply["result"] = {}
                else:
                    reply["error"] = {
                        "code": -32601,
                        "message": "Client method not supported",
                    }
                self.send(reply)
                continue
            if msg.get("id") != ident:
                continue
            if "error" in msg:
                raise RuntimeError(f"MCP {method}: {msg['error']}")
            return msg["result"]

    def tools(self):
        result, seen, cursor = {}, set(), None
        while True:
            page = self.request("tools/list", {"cursor": cursor} if cursor else {})
            result.update((tool["name"], tool) for tool in page["tools"])
            cursor = page.get("nextCursor")
            if not cursor:
                return result
            if cursor in seen:
                raise RuntimeError("Repeated MCP pagination cursor")
            seen.add(cursor)


def engineering_failed(response):
    if response.get("isError"):
        return True
    payloads = [response.get("structuredContent")]
    for item in response.get("content", []):
        if item.get("type") == "text":
            try:
                payloads.append(json.loads(item["text"]))
            except (ValueError, KeyError):
                pass
    return payloads_failed(payloads)


def start(java):
    jar = resolve_jar()
    env = java_environment()
    for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME"):
        if key in os.environ:
            env[key] = os.environ[key]
    command = [
        java,
        "-Dfile.encoding=UTF-8",
        "-Dstdout.encoding=UTF-8",
        "-Dquarkus.profile=stdio",
        "-Dquarkus.http.host=127.0.0.1",
        "-Dquarkus.http.port=0",
        "-jar",
        str(jar),
    ]
    return StdioSession(command, env)


def call(name, arguments, *, before_invoke=None):
    java = shutil.which("java")
    if not java:
        raise FileNotFoundError("Java 21+ not found on PATH")
    with start(java) as session:
        if name not in session.tools():
            raise RuntimeError("Tool unavailable or restricted")
        if before_invoke is not None:
            before_invoke()
        return invoke(session, name, arguments)


def invoke(session, name, arguments):
    try:
        return session.request("tools/call", {"name": name, "arguments": arguments})
    except (OSError, ImportError) as exc:
        raise RuntimeError(
            "MCP invocation failed. Do not retry automatically."
        ) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--doctor", action="store_true")
    group.add_argument("--list", action="store_true")
    group.add_argument("--describe", metavar="TOOL")
    group.add_argument("--call", metavar="TOOL")
    group.add_argument(
        "--batch",
        metavar="TOOL",
        help="read a JSON array of argument objects from stdin and run them in "
        "one Java process; print one response per line in input order",
    )
    args = parser.parse_args()
    java = shutil.which("java")
    if args.doctor:
        path, trusted = runtime_path()
        usable = path.is_file() and (trusted or verified(path))
        print(
            json.dumps(
                {
                    "release": RELEASE,
                    "java": java,
                    "runner": str(path),
                    "usable": usable,
                    "python_mcp_sdk_required": False,
                    "python_mcp_sdk_supported": sdk_supported(),
                }
            )
        )
        return 0 if java and usable else 2
    if not java:
        raise RuntimeError("Java 21+ not found on PATH")
    with start(java) as session:
        tools = session.tools()
        if args.list:
            print(json.dumps(sorted(tools), indent=2))
            return 0
        name = args.describe or args.call or args.batch
        if name not in tools:
            raise ValueError(f"MCP tool not advertised: {name}")
        if args.describe:
            print(json.dumps(tools[name]["inputSchema"], indent=2))
            return 0
        if args.batch:
            cases = json.load(sys.stdin)
            if not isinstance(cases, list) or not all(
                isinstance(case, dict) for case in cases
            ):
                raise ValueError("--batch expects a JSON array of argument objects")
            failed = False
            # Each case is sent once. A transport error stops the batch unreplayed.
            for case in cases:
                response = invoke(session, name, case)
                print(json.dumps(response, ensure_ascii=False, allow_nan=False))
                failed = failed or engineering_failed(response)
            return int(failed)
        response = invoke(session, name, json.load(sys.stdin))
        print(json.dumps(response, ensure_ascii=False, allow_nan=False))
        return int(engineering_failed(response))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(
            json.dumps(
                {"status": "error", "stage": "mcp_start_or_call", "message": str(exc)}
            ),
            file=sys.stderr,
        )
        sys.exit(1)
