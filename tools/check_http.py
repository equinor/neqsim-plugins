"""Qualify Streamable HTTP with the fixed public lab only. No routing from local failures."""

import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

SKILL = (
    Path(__file__).resolve().parents[1] / "plugins/neqsim/skills/neqsim"
)
sys.path.insert(0, str(SKILL / "scripts"))
from mcp_session import available_tools, resolve_jar, response_failed, verified


def approved_url(url):
    target = urlsplit(url)
    if (
        target.scheme != "https"
        or not target.hostname
        or target.username is not None
        or target.password is not None
        or target.query
        or target.fragment
        or not target.path.endswith("/mcp")
        or any(c.isspace() or c == "\\" for c in url)
    ):
        raise ValueError(
            "Require the operator-approved HTTPS MCP URL without credentials, query or fragment"
        )
    return url


async def check(url, token=None):
    async with httpx.AsyncClient(
        follow_redirects=False, trust_env=False, timeout=60
    ) as client:
        if token is not None:
            challenge = await client.post(
                url,
                headers={"Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "method": "tools/list", "params": {}, "id": 1},
            )
            if challenge.status_code not in (401, 403):
                raise RuntimeError(
                    "Expected anonymous access to be refused before sending a credential"
                )
            client.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(url, http_client=client) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as s:
                await s.initialize()
                tools = await available_tools(s)
                if "runFlash" not in tools:
                    raise RuntimeError("runFlash unavailable")
                request = json.loads(
                    (SKILL / "references/methane-water.json").read_text()
                )
                result = await s.call_tool("runFlash", request)
                p = json.loads(result.content[0].text)
                if (
                    response_failed(result)
                    or p["status"] != "success"
                    or p["provenance"]["converged"] is not True
                    or p["qualityGate"]["verdict"] != "passed"
                    or p["data"]["flash"]["model"] != "CPA"
                ):
                    raise ValueError("Unqualified flash result")
                gas = p["data"]["fluid"]["composition"]["gas"]["water"]
                if gas["unit"] != "mole fraction" or not math.isclose(
                    float(gas["value"]), 0.0006868143793766841, rel_tol=0, abs_tol=1e-8
                ):
                    raise ValueError("CPA reference mismatch")
                print(
                    "Streamable HTTP passed",
                    len(tools),
                    "tools. Wet gas water mole fraction",
                    gas["value"],
                )


async def loopback():
    jar = resolve_jar()
    if not verified(jar):
        raise ValueError("Use the pinned public runner")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "JAVA_HOME", "SYSTEMROOT")
        if k in os.environ
    }
    process = subprocess.Popen(
        [
            "java",
            "-Xmx384m",
            "-XX:ActiveProcessorCount=2",
            "-Dquarkus.http.host=127.0.0.1",
            f"-Dquarkus.http.port={port}",
            "-jar",
            str(jar),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        env=env,
    )
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise RuntimeError("HTTP process exited before readiness")
            try:
                _, w = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(0.2)
                continue
            w.close()
            await w.wait_closed()
            break
        else:
            raise TimeoutError("HTTP server unavailable")
        await check(f"http://127.0.0.1:{port}/mcp")
    finally:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--approved-hosted-test",
        action="store_true",
        help="Use only for an explicitly authorized test",
    )
    args = parser.parse_args()
    if args.approved_hosted_test:
        url = approved_url(os.environ["NEQSIM_HOSTED_URL"])
        token = os.environ["NEQSIM_HOSTED_TOKEN"]
        if not token.strip():
            parser.error("Missing service credential")
        asyncio.run(check(url, token))
    else:
        asyncio.run(loopback())
