"""Integration tests for H06, H07, C-08 and C-10 through public entry points only.

The Núcleo runs these in Compose; the builder does not. Counters and history are read
through new ``hap_observer`` connections, request rows and orphan checks through new
``hap_agent`` connections, always after the producing processes have exited. The
lost-commit case (``indeterminate``) is covered by unit tests only.
"""

import asyncio
import time
import uuid
from datetime import timedelta
from typing import Any

from tests.integration.public import (
    BASE,
    HOST,
    MARGIN,
    NAME,
    PORT,
    counters,
    create,
    db_connection,
    db_now,
    decide,
    execute,
    positive_control,
    stored,
    wait_db_until,
)
from tests.support import call_tool, connect_as, mcp_session

TTL = 12


def history(request_id: str) -> list[str]:
    """Committed history outcomes of a request, oldest first (new ``hap_observer`` connection)."""
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute(
            "SELECT outcome FROM hap.invocation_history WHERE request_id = %s ORDER BY history_id",
            (request_id,),
        ).fetchall()
    return [str(r[0]) for r in rows]


def orphans(request_id: str) -> list[str]:
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute(
            "SELECT outcome FROM hap.orphan_invocations WHERE request_id = %s", (request_id,)
        ).fetchall()
    return [str(r[0]) for r in rows]


def request_exists(request_id: str) -> bool:
    with connect_as(HOST, int(PORT), NAME, "hap_agent", BASE / "tests") as conn:
        row = conn.execute(
            "SELECT count(*) FROM hap.requests WHERE request_id = %s", (request_id,)
        ).fetchone()
    return row is not None and row[0] > 0


async def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        return await call_tool(session, tool, arguments)


async def test_h06_pending_rejection_is_recorded() -> None:
    before = counters()
    request_id = await create("A")
    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert history(request_id) == ["created", "rejected"]
    assert counters() == before
    await positive_control("A")


async def test_h06_denied_rejection_is_recorded() -> None:
    before = counters()
    request_id = await create("B")
    decide("deny", request_id)
    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert history(request_id) == ["created", "rejected"]
    assert counters() == before
    await positive_control("B")


async def test_h06_expired_transition_and_record_are_committed() -> None:
    before = counters()
    request_id = await create("A", ttl=TTL)
    decide("approve", request_id)
    monitor = db_connection()
    try:
        row = stored(request_id)
        assert row["expires_at"] - db_now(monitor) >= MARGIN, "timing precondition not met"
        await wait_db_until(monitor, row["expires_at"] + timedelta(seconds=1))
    finally:
        monitor.close()
    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert stored(request_id)["status"] == "expired"
    assert history(request_id) == ["created", "rejected"]
    assert counters() == before
    await positive_control("A")


async def test_h06_unknown_request_goes_to_orphan_invocations() -> None:
    execute_id = str(uuid.uuid4())
    read_id = str(uuid.uuid4())
    first = await call("execute_request", {"request_id": execute_id})
    second = await call("get_request", {"request_id": read_id})
    assert first["outcome"] == "rejected" and second["outcome"] == "rejected"
    assert orphans(execute_id) == ["rejected"]
    assert orphans(read_id) == ["rejected"]
    assert not request_exists(execute_id) and not request_exists(read_id)


async def test_h06_success_and_replay_are_recorded_once_each() -> None:
    request_id = await create("A")
    decide("approve", request_id)
    first = await execute(request_id)
    replay = await execute(request_id)
    assert first["outcome"] == "executed", first
    assert replay["outcome"] == "replayed", replay
    assert history(request_id) == ["created", "executed", "replayed"]


async def test_c08_two_concurrent_executions_consume_the_approval_once() -> None:
    request_id = await create("A")
    decide("approve", request_id)
    before = counters()
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as one:
        async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as two:
            replies = await asyncio.gather(
                call_tool(one, "execute_request", {"request_id": request_id}),
                call_tool(two, "execute_request", {"request_id": request_id}),
            )
    outcomes = sorted(r["outcome"] for r in replies)
    assert outcomes.count("executed") == 1, replies
    assert all(o in {"executed", "replayed", "rolled_back"} for o in outcomes), replies
    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]
    assert stored(request_id)["status"] == "executed"
    assert history(request_id).count("executed") == 1


# Declared bounds (E1-P4, E1-P7): request-row wait 3 s, follow-up wait 2 s, plus a margin
# for connections and statements. The lock is held longer than every bound.
REQUEST_LOCK_WAIT = 3.0
FOLLOW_UP_WAIT = 2.0
REPLY_MARGIN = 4.0
NOT_RECORDED = "rolled back; invocation not recorded"


async def test_c10_lock_timeout_is_a_confirmed_no_effect() -> None:
    request_id = await create("A")
    decide("approve", request_id)
    before = counters()
    holder = db_connection()
    try:
        holder.execute("SELECT 1 FROM hap.requests WHERE request_id = %s FOR UPDATE", (request_id,))
        started = time.monotonic()
        reply = await execute(request_id)
        elapsed = time.monotonic() - started
        # The reply arrives while the lock is STILL held, within the declared bounds.
        assert elapsed < REQUEST_LOCK_WAIT + FOLLOW_UP_WAIT + REPLY_MARGIN, elapsed
        assert reply["outcome"] == "rolled_back", reply
        assert reply["request_id"] == request_id, reply
        assert reply["reason"] == NOT_RECORDED, reply
        assert reply["status"] in ("approved", None), reply
        # No effect; observed through new connections while the lock is held.
        assert counters() == before
        assert stored(request_id)["status"] == "approved"
        assert history(request_id) == ["created"]
    finally:
        holder.rollback()
        holder.close()

    retry = await execute(request_id)
    assert retry["outcome"] == "executed", retry
    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]
