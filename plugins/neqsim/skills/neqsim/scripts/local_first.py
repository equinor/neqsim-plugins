"""Prefer in-session Java MCP and never forward inputs to a hosted service."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

# Hosts that set PYTHONSAFEPATH=1 (or run python -P) omit the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

REF = Path(__file__).resolve().parent.parent / "references"


def direct_lab(arguments, reason):
    # An explicit narrow adapter avoids silently dropping arbitrary tool settings.
    fixture = json.loads((REF / "methane-water.json").read_text())
    t = arguments.get("temperature")
    if (
        type(t) not in (int, float)
        or not 293.15 <= t <= 303.15
        or arguments != {**fixture, "temperature": t}
    ):
        raise ValueError("Direct fallback only supports the public CPA lab at 20–30 °C")
    from flash import methane_water_flash
    from water_lab import check

    result = methane_water_flash(t)
    return {
        "route": "local-jpype",
        "fallback_reason": reason,
        "result": result,
        "checks": check(result),
    }


async def execute(name, arguments, *, allow_lab=True):
    if not isinstance(arguments, dict):
        raise ValueError("Expected JSON object arguments")
    invoked = False
    try:
        from mcp_session import (
            available_tools,
            open_session,
            response_failed,
            sdk_supported,
        )

        # A missing SDK or an untested major version uses the bundled client.
        if not sdk_supported():
            from mcp_stdio import call, engineering_failed

            def mark_invoked():
                nonlocal invoked
                invoked = True

            # Discovery may fail before Java receives a calculation. Once a call
            # starts, even a timeout or a cleanup error must never replay it.
            response = await asyncio.to_thread(
                call, name, arguments, before_invoke=mark_invoked
            )
            return {
                "route": "local-stdio",
                "failed": engineering_failed(response),
                "response": response,
            }

        async with open_session() as session:
            tools = await available_tools(session)
            if name in tools:
                invoked = True
                response = await session.call_tool(name, arguments)
                return {
                    "route": "local-stdio",
                    "failed": response_failed(response),
                    "response": response.model_dump(
                        mode="json", by_alias=True, exclude_none=True
                    ),
                }
            raise RuntimeError(
                "Tool unavailable or restricted. Check the session policy."
            )
    except (ImportError, FileNotFoundError, TimeoutError, ConnectionError) as exc:
        if invoked:
            raise
        reason = "local startup or discovery failed (" + type(exc).__name__ + ")"
    if (
        name == "runFlash"
        and allow_lab
        and not os.getenv("NEQSIM_MCP_JAR")
        and os.getenv("NEQSIM_REQUIRE_MCP", "0") == "0"
    ):
        return direct_lab(arguments, reason)
    raise RuntimeError(
        reason
        + ". No remote retry. Check local requirements or use an approved local API."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool")
    parser.add_argument("--require-mcp", action="store_true")
    args = parser.parse_args()
    result = asyncio.run(
        execute(args.tool, json.load(sys.stdin), allow_lab=not args.require_mcp)
    )
    print(json.dumps(result, allow_nan=False))
    sys.exit(int(result.get("failed", False)))
