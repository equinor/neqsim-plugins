"""Start NeqSim's official Java MCP server over stdio in the current session."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

RELEASE = "3.31.0"
JAR_NAME = f"neqsim-mcp-server-{RELEASE}-runner.jar"
JAR_URL = f"https://github.com/equinor/neqsim/releases/download/v{RELEASE}/{JAR_NAME}"
SHA256 = "937959d051ab3689289839fc59e5f1d0595b6515d9966d9588220efc4141f20e"
SDK_VERSION = "1.29.0"


def sdk_supported():
    """True only when the installed Python MCP SDK shares the tested major version.

    A host may preinstall another major release whose client API differs. The
    bundled standard-library client in mcp_stdio.py is used in that case.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        installed = version("mcp")
    except PackageNotFoundError:
        return False
    return installed.split(".")[0] == SDK_VERSION.split(".")[0]


def verified(path):
    with path.open("rb") as file:
        digest = hashlib.sha256()
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest() == SHA256


def resolve_jar():
    override = os.environ.get("NEQSIM_MCP_JAR")
    if override:
        jar = Path(override).expanduser().resolve(strict=True)
        if not jar.is_file():
            raise ValueError(f"Expected a JAR file: {jar}")
        return jar
    cache = Path(
        os.environ.get("NEQSIM_MCP_CACHE", Path.home() / ".cache/neqsim-session")
    )
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / JAR_NAME
    if target.exists() and verified(target):
        return target.resolve()
    if os.environ.get("NEQSIM_OFFLINE") == "1":
        raise FileNotFoundError(
            "Offline mode requires a cached verified runner or NEQSIM_MCP_JAR"
        )
    with NamedTemporaryFile(dir=cache, delete=False) as temp:
        partial = Path(temp.name)
    try:
        with urlopen(JAR_URL, timeout=120) as source, partial.open("wb") as dest:
            shutil.copyfileobj(source, dest)
        if not verified(partial):
            raise ValueError(f"Release checksum mismatch for {JAR_NAME}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target.resolve()


def java_environment():
    # Carry the configured NeqSim deployment policy into the SDK's minimal child environment.
    env = {
        key: value
        for key, value in os.environ.items()
        if (
            key.startswith(("NEQSIM_", "QUARKUS_"))
            and not key.startswith("NEQSIM_HOSTED_")
        )
        or key
        in ("JAVA_HOME", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "LANG", "LC_ALL")
    }
    env.setdefault("JAVA_TOOL_OPTIONS", "-Xms32m -Xmx384m -XX:ActiveProcessorCount=2")
    return env


@asynccontextmanager
async def open_session():
    """Reuse a single Java process across tool discovery and a complete study."""
    if not sdk_supported():
        raise ImportError(
            f"open_session needs the Python MCP SDK mcp=={SDK_VERSION} (same major "
            "version). Install it in a virtual environment or use mcp_stdio.py, "
            "which needs no SDK."
        )
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = java_environment()
    server = StdioServerParameters(
        env=env,
        command="java",
        args=[
            "-Dfile.encoding=UTF-8",
            "-Dstdout.encoding=UTF-8",
            "-Dquarkus.profile=stdio",
            "-Dquarkus.http.host=127.0.0.1",
            "-Dquarkus.http.port=0",
            "-jar",
            str(resolve_jar()),
        ],
    )
    async with (
        stdio_client(server) as streams,
        ClientSession(*streams, read_timeout_seconds=timedelta(minutes=2)) as session,
    ):
        await session.initialize()
        yield session


async def available_tools(session):
    tools = {}
    cursor = None
    seen = set()
    while True:
        page = await session.list_tools(cursor=cursor)
        tools.update((tool.name, tool) for tool in page.tools)
        cursor = page.nextCursor
        if not cursor:
            return tools
        if cursor in seen:
            raise RuntimeError("Repeated MCP pagination cursor")
        seen.add(cursor)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true")
    action.add_argument("--describe", metavar="TOOL")
    action.add_argument("--call", metavar="TOOL", help="read JSON arguments from stdin")
    args = parser.parse_args()
    async with open_session() as session:
        tools = await available_tools(session)
        if args.list:
            print(json.dumps(sorted(tools), indent=2))
            return 0
        name = args.describe or args.call
        if name not in tools:
            print(f"Tool unavailable: {name}", file=sys.stderr)
            return 2
        if args.describe:
            print(json.dumps(tools[name].inputSchema, indent=2))
            return 0
        response = await session.call_tool(name, json.load(sys.stdin))
        print(response.model_dump_json(by_alias=True, exclude_none=True))
        return int(response_failed(response))


def response_failed(response):
    """Preserve the envelope but signal explicit engineering failures to callers."""
    if response.isError:
        return True
    payloads = [getattr(response, "structuredContent", None)]
    for item in response.content:
        if item.type == "text":
            try:
                payloads.append(json.loads(item.text))
            except ValueError:
                continue
    return payloads_failed(payloads)


def payloads_failed(payloads):
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        if payload.get("success") is False or payload.get("converged") is False:
            return True
        if str(payload.get("status")).lower() in {
            "error",
            "failed",
            "failure",
            "blocked",
            "approval_required",
            "invalid",
        }:
            return True
        provenance = payload.get("provenance")
        if isinstance(provenance, dict) and provenance.get("converged") is False:
            return True
        gate = payload.get("qualityGate")
        if isinstance(gate, dict) and str(gate.get("verdict")).lower() in {
            "failed",
            "blocked",
            "fail",
        }:
            return True
    return False


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
