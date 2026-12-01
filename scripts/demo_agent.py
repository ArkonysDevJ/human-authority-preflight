"""Scripted demo agent: uses only the public MCP tools of HAP.

It creates three requests (two on counter A, one on B), acts on each one as soon as it is
decided: an approved request is executed in the same poll, and every state change is printed
once. It reads its connection from the same environment as ``python -m hap.mcp_server``
(``HAP_DB_HOST``, ``HAP_DB_PORT``, ``HAP_DB_NAME``, ``HAP_SECRET_DIR``) and starts that server
over stdio.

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
    parser.add_argument("--interval", type=_positive, default=3.0, help="seconds between polls")
    parser.add_argument(
        "--server-log", action="store_true", help="show the MCP server log (hidden by default)"
    )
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
            previous = replies[index]["status"]
            replies[index] = await _call(
                session, "get_request", {"request_id": replies[index]["request_id"]}
            )
            status = replies[index]["status"]
            if status == previous:
                continue
            if status == "approved":
                # An approval does not extend the deadline: act in this same poll.
                out(f"[{index + 1}] approved: {json.dumps(replies[index])}")
                replies[index] = await _call(
                    session, "execute_request", {"request_id": replies[index]["request_id"]}
                )
                out(f"[{index + 1}] executed: {json.dumps(replies[index])}")
                open_requests.discard(index)
            elif status in DECIDED:
                out(f"[{index + 1}] {status}: {json.dumps(replies[index])}")
                open_requests.discard(index)
        if not open_requests:
            break
        if poll < polls - 1:
            await sleep(interval)

    for index in sorted(open_requests):
        out(f"[{index + 1}] not decided in time: {json.dumps(replies[index])}")
    return replies


# Python 3.12 launcher: mcp 1.1.2 gives the child the agent's stderr, so the child sends its own
# file descriptor 2 to the null device before it runs the server.
QUIET_LAUNCHER = (
    "import os, runpy; os.dup2(os.open(os.devnull, os.O_WRONLY), 2); "
    "runpy.run_module('hap.mcp_server', run_name='__main__', alter_sys=True)"
)


def server_parameters(env: dict[str, str], *, server_log: bool) -> Any:
    from mcp import StdioServerParameters

    args = ["-m", "hap.mcp_server"] if server_log else ["-c", QUIET_LAUNCHER]
    return StdioServerParameters(command=sys.executable, args=args, env=env)


async def _main(args: argparse.Namespace) -> int:
    from mcp import ClientSession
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
    params = server_parameters(env, server_log=args.server_log)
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
