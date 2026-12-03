"""Integration tests for R13 (E1-P8): the published contract declares the catalog.

The Núcleo runs these in Compose; the builder does not. They go through the real stdio MCP
transport against the real database. New orphan rows are read through a new ``hap_observer``
connection (the existing read-only path of ``test_public_contract``), by identifier greater than
the highest one seen before the call, so the volume limit cannot hide a new row.
"""

from typing import Any

import pytest

from hap.catalog import CATALOG
from tests.integration.public import BASE, HOST, NAME, PORT
from tests.support import call_tool, connect_as, mcp_session

FIELDS = {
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

# name -> (arguments, label recorded for the invocation)
BAD_REQUESTS: dict[str, tuple[dict[str, Any], str]] = {
    "unknown operation": ({"operation": "reset", "params": {}}, "reset"),
    "invalid counter": ({"operation": "increment", "params": {"counter": "C"}}, "increment"),
    "extra key in params": (
        {"operation": "increment", "params": {"counter": "A", "extra": 1}},
        "increment",
    ),
    "missing counter": ({"operation": "increment", "params": {}}, "increment"),
}


def last_orphan_id() -> int:
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        row = conn.execute("SELECT COALESCE(MAX(invocation_id), 0) FROM hap.orphan_invocations")
        found = row.fetchone()
    assert found is not None
    return int(found[0])


def orphans_after(invocation_id: int) -> list[tuple[str, str]]:
    """The (operation, outcome) of every orphan row added after ``invocation_id``."""
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute(
            "SELECT operation, outcome FROM hap.orphan_invocations "
            "WHERE invocation_id > %s ORDER BY invocation_id",
            (invocation_id,),
        ).fetchall()
    return [(str(r[0]), str(r[1])) for r in rows]


async def test_list_tools_publishes_the_enum_and_the_params_rule_per_operation() -> None:
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        listed = await session.list_tools()
    tool = {t.name: t for t in listed.tools}["request_operation"]
    schema = tool.inputSchema
    assert schema["properties"]["operation"] == {"type": "string", "enum": sorted(CATALOG)}
    rules = {
        entry["if"]["properties"]["operation"]["const"]: entry["then"]["properties"]["params"]
        for entry in schema["allOf"]
    }
    assert rules == {name: CATALOG[name]["params_schema"] for name in CATALOG}
    assert schema["required"] == ["operation", "params"]
    assert schema["additionalProperties"] is False
    assert tool.description is not None
    for name in CATALOG:
        assert name in tool.description


@pytest.mark.parametrize("case", list(BAD_REQUESTS))
async def test_bad_request_is_rejected_by_schema_and_still_recorded_once(case: str) -> None:
    arguments, label = BAD_REQUESTS[case]
    before = last_orphan_id()
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        reply = await call_tool(session, "request_operation", arguments)
    assert set(reply) == FIELDS, reply
    assert reply["outcome"] == "rejected" and reply["reason"] == "invalid input", reply
    assert reply["request_id"] is None and reply["status"] is None, reply
    assert orphans_after(before) == [(label, "rejected")]
