"""
Integration tests C-01 to C-04 and JSONB through the public entry points only.

Producers: ``python -m hap.mcp_server`` over stdio and ``python -m hap.decide``.
Observers: new connections opened after the producing process has exited, as roles other
than ``hap_executor``: ``hap_observer`` for counters, ``hap_agent`` (read-only on requests)
for request state. ``hap_observer`` has no grant on ``hap.requests``; roles are unchanged.

The Núcleo runs these tests in Compose. The builder does not.
"""

import os
from pathlib import Path
from typing import Any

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


def stored(request_id: str) -> dict[str, Any] | None:
    """Read a request through a new ``hap_agent`` connection (never the producing role)."""
    with connect_as(HOST, int(PORT), NAME, "hap_agent", BASE / "tests") as conn:
        row = conn.execute(
            "SELECT status, params, result, outcome FROM hap.requests WHERE request_id = %s",
            (request_id,),
        ).fetchone()
    if row is None:
        return None
    return {"status": row[0], "params": row[1], "result": row[2], "outcome": row[3]}


def decide(action: str, request_id: str) -> dict[str, Any]:
    """Run the decision CLI as its own process and return its parsed output."""
    import json

    done = run_module("hap.decide", BASE / "decide", HOST, PORT, NAME, args=[action, request_id])
    assert done.returncode == 0, done.stderr
    parsed = json.loads(done.stdout)
    assert isinstance(parsed, dict)
    return parsed


async def create(counter: str) -> str:
    """Create a request with a client that is closed before this function returns."""
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        reply = await call_tool(
            session, "request_operation", {"operation": "increment", "params": {"counter": counter}}
        )
    assert reply["status"] == "pending", reply
    return str(reply["request_id"])


async def execute(request_id: str) -> dict[str, Any]:
    """Execute with a new client."""
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        return await call_tool(session, "execute_request", {"request_id": request_id})


async def positive_control(counter: str) -> None:
    """An approved request adds exactly one unit, so 'no effect' cannot be a dead system."""
    before = counters()
    request_id = await create(counter)
    decide("approve", request_id)
    reply = await execute(request_id)
    assert reply["status"] == "executed", reply
    after = counters()
    assert after[counter] == before[counter] + 1
    other = "B" if counter == "A" else "A"
    assert after[other] == before[other]


async def test_c01_pending_request_no_effect() -> None:
    before = counters()
    request_id = await create("A")

    row = stored(request_id)
    assert row is not None and row["status"] == "pending"

    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert counters() == before
    row = stored(request_id)
    assert row is not None and row["status"] == "pending"

    await positive_control("A")


async def test_c02_denied_request_no_effect() -> None:
    before = counters()
    request_id = await create("B")
    decided = decide("deny", request_id)
    assert decided["status"] == "denied"

    row = stored(request_id)
    assert row is not None and row["status"] == "denied"

    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert counters() == before
    row = stored(request_id)
    assert row is not None and row["status"] == "denied"

    await positive_control("B")


async def test_c03_one_approval_exactly_one_effect() -> None:
    before = counters()
    request_id = await create("A")
    decide("approve", request_id)

    row = stored(request_id)
    assert row is not None and row["status"] == "approved"
    assert counters() == before

    reply = await execute(request_id)
    assert reply["status"] == "executed", reply
    assert reply["outcome"] == "executed"

    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]
    row = stored(request_id)
    assert row is not None
    assert row["status"] == "executed"
    assert row["result"] == reply["result"]
    assert row["result"] == {"counter": "A", "new_value": after["A"]}


async def test_c04_replay_returns_stored_result_and_new_request_needs_approval() -> None:
    request_id = await create("A")
    decide("approve", request_id)
    first = await execute(request_id)
    assert first["status"] == "executed", first
    after_first = counters()

    replay = await execute(request_id)
    assert replay["outcome"] == "replayed", replay
    assert replay["result"] == first["result"]
    assert counters() == after_first

    second_id = await create("A")
    refused = await execute(second_id)
    assert refused["outcome"] == "rejected", refused
    assert counters() == after_first
    row = stored(second_id)
    assert row is not None and row["status"] == "pending"


async def test_jsonb_values_round_trip_from_a_new_connection() -> None:
    request_id = await create("B")
    decide("approve", request_id)
    reply = await execute(request_id)
    assert reply["status"] == "executed", reply

    row = stored(request_id)
    assert row is not None
    assert isinstance(row["params"], dict)
    assert row["params"] == {"counter": "B"}
    assert isinstance(row["result"], dict)
    assert set(row["result"]) == {"counter", "new_value"}
    assert row["result"]["counter"] == "B"
    assert type(row["result"]["new_value"]) is int
    assert row["result"] == reply["result"]
