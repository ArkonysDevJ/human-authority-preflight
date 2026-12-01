"""Scripted demo agent: uses only the public MCP tools of HAP.

It creates three requests (two on counter A, one on B), waits until each one is decided or
has expired, executes the approved ones and prints every reply. It reads its connection from
the same environment as ``python -m hap.mcp_server`` (``HAP_DB_HOST``, ``HAP_DB_PORT``,
``HAP_DB_NAME``, ``HAP_SECRET_DIR``) and starts that server over stdio.

The wait is bounded by a number of polls, not by a clock.
"""

import argparse
import asyncio
import json
import math
import os
import sys
from collections.abc import Awaitable, Callable
from typing import Any

PLAN = ("A", "A", "B")
PUBLIC_FIELDS = frozenset(
    {
        "request_id",
        "operation",
        "params",
        "status",
        "created_at",
        "expires_at",
        "result",
        "outcome",
        "reason",
    }
)
DECIDED = frozenset({"approved", "denied", "expired", "failed", "executed"})


def _positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="demo_agent", description="Scripted agent for the HAP demo (public MCP tools only)."
    )
    parser.add_argument("--timeout", type=_positive, default=120.0, help="seconds to wait")
    parser.add_argument("--interval", type=_positive, default=1.0, help="seconds between polls")
    return parser.parse_args(argv)


def parse_reply(result: Any) -> dict[str, Any]:
    """The one JSON text reply of a tool, which must have exactly the nine public fields."""
    try:
        parsed = json.loads(result.content[0].text)
    except (AttributeError, IndexError, TypeError, ValueError):
        raise ValueError("unreadable reply from the MCP server") from None
    if not isinstance(parsed, dict) or set(parsed) != PUBLIC_FIELDS:
        raise ValueError("reply does not have the public shape")
    return parsed


async def _call(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return parse_reply(await session.call_tool(name, arguments))


async def run_demo(
    session: Any,
    *,
    polls: int,
    interval: float,
    sleep: Callable[[float], Awaitable[None]],
    out: Callable[[str], None],
) -> list[dict[str, Any]]:
    """Run the scripted flow on an initialized MCP session; return each request's final reply."""
    replies: list[dict[str, Any]] = []
    for number, counter in enumerate(PLAN, start=1):
        reply = await _call(
            session, "request_operation", {"operation": "increment", "params": {"counter": counter}}
        )
        out(f"[{number}] created on {counter}: {json.dumps(reply)}")
        replies.append(reply)

    open_requests = set(range(len(replies)))
    for poll in range(polls):
        for index in sorted(open_requests):
            replies[index] = await _call(
                session, "get_request", {"request_id": replies[index]["request_id"]}
            )
            if replies[index]["status"] in DECIDED:
                open_requests.discard(index)
                out(f"[{index + 1}] {replies[index]['status']}: {json.dumps(replies[index])}")
        if not open_requests:
            break
        if poll < polls - 1:
            await sleep(interval)

    for index, reply in enumerate(replies):
        if index in open_requests:
            out(f"[{index + 1}] not decided in time: {json.dumps(reply)}")
        elif reply["status"] == "approved":
            replies[index] = await _call(
                session, "execute_request", {"request_id": reply["request_id"]}
            )
            out(f"[{index + 1}] executed: {json.dumps(replies[index])}")
    return replies


async def _main(args: argparse.Namespace) -> int:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    names = (
        "HAP_DB_HOST",
        "HAP_DB_PORT",
        "HAP_DB_NAME",
        "HAP_SECRET_DIR",
        "HAP_REQUEST_TTL_SECONDS",
    )
    env = {
        "PATH": os.environ.get("PATH", ""),
        **{n: os.environ[n] for n in names if n in os.environ},
    }
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    params = StdioServerParameters(command=sys.executable, args=["-m", "hap.mcp_server"], env=env)
    polls = max(1, math.ceil(args.timeout / args.interval))
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await run_demo(
                    session, polls=polls, interval=args.interval, sleep=asyncio.sleep, out=print
                )
    except ValueError:
        print("demo: the MCP server sent a reply that is not in the public shape", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main(parse_args(sys.argv[1:] if argv is None else argv)))


if __name__ == "__main__":
    sys.exit(main())
