"""Helpers for integration tests that use only public entry points.

Producers: ``python -m hap.mcp_server`` over stdio and ``python -m hap.decide``.
Observers: new connections opened after the producing process exited, as roles other than
``hap_executor``: ``hap_observer`` for counters and ``hap_agent`` for request rows.
Waits use the database clock, never the host clock.
"""

import asyncio
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from tests.support import call_tool, connect_as, mcp_session, run_module

BASE = Path(os.environ.get("HAP_TEST_SECRETS", "/run/hap-secrets"))
HOST = os.environ.get("HAP_DB_HOST", "")
PORT = os.environ.get("HAP_DB_PORT", "")
NAME = os.environ.get("HAP_DB_NAME", "")


def counters() -> dict[str, int]:
    """Read counters through a new ``hap_observer`` connection."""
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute("SELECT counter_name, counter_value FROM hap.resource").fetchall()
    return {str(name): int(value) for name, value in rows}


def stored(request_id: str) -> dict[str, Any]:
    """Read a request through a new ``hap_agent`` connection."""
    with connect_as(HOST, int(PORT), NAME, "hap_agent", BASE / "tests") as conn:
        row = conn.execute(
            "SELECT status, expires_at, result FROM hap.requests WHERE request_id = %s",
            (request_id,),
        ).fetchone()
    assert row is not None, "request row not visible from a new connection"
    return {"status": row[0], "expires_at": row[1], "result": row[2]}


def db_connection() -> psycopg.Connection[Any]:
    """Preparation or monitoring connection (declared preparation path), autocommit off."""
    return connect_as(HOST, int(PORT), NAME, "hap_executor", BASE / "tests")


def db_now(conn: psycopg.Connection[Any]) -> datetime:
    row = conn.execute("SELECT clock_timestamp()").fetchone()
    assert row is not None
    now = row[0]
    conn.rollback()
    return now  # type: ignore[no-any-return]


async def wait_db_until(conn: psycopg.Connection[Any], moment: datetime) -> None:
    """Wait until the database clock has reached ``moment``."""
    while db_now(conn) < moment:
        await asyncio.sleep(0.2)


async def wait_for_lock_wait(conn: psycopg.Connection[Any], timeout: float = 30.0) -> None:
    """Wait until a ``hap_executor`` backend is waiting on a lock (the server is blocked)."""
    waited = 0.0
    while waited < timeout:
        row = conn.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE usename = 'hap_executor' AND wait_event_type = 'Lock'"
        ).fetchone()
        conn.rollback()
        if row is not None and row[0] > 0:
            return
        await asyncio.sleep(0.2)
        waited += 0.2
    raise AssertionError("the execution never waited on the resource lock")


def decide_raw(action: str, request_id: str) -> subprocess.CompletedProcess[str]:
    return run_module("hap.decide", BASE / "decide", HOST, PORT, NAME, args=[action, request_id])


def decide(action: str, request_id: str) -> None:
    done = decide_raw(action, request_id)
    assert done.returncode == 0, done.stderr


async def create(counter: str, ttl: int | None = None) -> str:
    """Create a request; the client is closed before this returns."""
    extra = {"HAP_REQUEST_TTL_SECONDS": str(ttl)} if ttl is not None else None
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME, extra) as session:
        reply = await call_tool(
            session,
            "request_operation",
            {"operation": "increment", "params": {"counter": counter}},
        )
    assert reply["status"] == "pending", reply
    return str(reply["request_id"])


async def execute(request_id: str) -> dict[str, Any]:
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        return await call_tool(session, "execute_request", {"request_id": request_id})


async def positive_control(counter: str) -> None:
    """An approved request, default TTL, adds exactly one unit: the system is alive."""
    before = counters()
    request_id = await create(counter)
    decide("approve", request_id)
    reply = await execute(request_id)
    assert reply["status"] == "executed", reply
    after = counters()
    assert after[counter] == before[counter] + 1
    other = "B" if counter == "A" else "A"
    assert after[other] == before[other]


MARGIN = timedelta(seconds=2)
