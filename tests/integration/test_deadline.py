"""Integration tests C-06, C-07, C-09 and the C-09 control (deadline on the database clock).

The Núcleo runs these in Compose. The builder does not. Margins are explained in
``.kiro/specs/e1-p3-deadline/design.md``: TTL 12 s for flows that must start before the
deadline (at least 2 s must remain when the lock wait is observed), TTL 3 s when the
request must expire before the decision, and 1 to 1.5 s of slack after the deadline.
"""

import asyncio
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
    decide_raw,
    execute,
    positive_control,
    stored,
    wait_db_until,
    wait_for_lock_wait,
)
from tests.support import call_tool, mcp_session

TTL = 12


async def blocked_execution(
    release_after_deadline: bool,
) -> tuple[str, dict[str, Any], dict[str, int]]:
    """Approve a request, hold the resource lock, run ``execute_request`` into the wait."""
    request_id = await create("A", ttl=TTL)
    decide("approve", request_id)
    before = counters()

    lock = db_connection()
    monitor = db_connection()
    try:
        lock.execute("SELECT 1 FROM hap.resource WHERE counter_name = 'A' FOR UPDATE")
        async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
            task = asyncio.create_task(
                call_tool(session, "execute_request", {"request_id": request_id})
            )
            await wait_for_lock_wait(monitor)
            expires_at = stored(request_id)["expires_at"]
            assert expires_at - db_now(monitor) >= MARGIN, "timing precondition not met"
            if release_after_deadline:
                await wait_db_until(monitor, expires_at + timedelta(seconds=1.5))
            lock.rollback()
            reply = await task
    finally:
        lock.close()
        monitor.close()
    return request_id, reply, before


async def test_c09_lock_wait_cannot_bypass_the_deadline() -> None:
    request_id, reply, before = await blocked_execution(release_after_deadline=True)

    assert reply["status"] != "executed", reply
    assert reply["outcome"] != "executed", reply
    assert counters() == before
    assert stored(request_id)["status"] == "expired"

    await positive_control("A")


async def test_c09_control_released_before_the_deadline_executes_once() -> None:
    request_id, reply, before = await blocked_execution(release_after_deadline=False)

    assert reply["status"] == "executed", reply
    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]
    assert stored(request_id)["status"] == "executed"


async def test_c06_decision_after_the_deadline_is_rejected() -> None:
    before = counters()
    request_id = await create("B", ttl=3)
    monitor = db_connection()
    try:
        await wait_db_until(monitor, stored(request_id)["expires_at"] + timedelta(seconds=1))
    finally:
        monitor.close()

    done = decide_raw("approve", request_id)
    assert done.returncode != 0, done.stdout

    assert stored(request_id)["status"] == "expired"
    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert counters() == before

    await positive_control("B")


async def test_c07_approved_request_that_expires_unexecuted_has_no_effect() -> None:
    before = counters()
    request_id = await create("A", ttl=TTL)
    decide("approve", request_id)

    monitor = db_connection()
    try:
        row = stored(request_id)
        assert row["status"] == "approved"
        assert row["expires_at"] - db_now(monitor) >= MARGIN, "timing precondition not met"
        await wait_db_until(monitor, row["expires_at"] + timedelta(seconds=1))
    finally:
        monitor.close()

    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert reply["status"] != "executed"
    assert counters() == before
    assert stored(request_id)["status"] == "expired"

    await positive_control("A")
