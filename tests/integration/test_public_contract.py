"""Integration tests C-13, C-14, C-17 and C-18 (public contract, BOM transport).

The Núcleo runs these in Compose; the builder does not. Each test starts its own server
process over stdio. The C-18 tests write the bytes themselves and do not use the SDK
client, which may normalize the stream.
"""

import json
import os
import subprocess
import sys
import uuid
from typing import Any

from tests.integration.public import BASE, HOST, NAME, PORT, counters, create
from tests.support import call_tool, connect_as, list_mcp_tools, mcp_session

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
STATUSES = {"pending", "approved", "denied", "expired", "executed", "failed"}
MARK = f"SYNTH-MARKER-{uuid.uuid4().hex[:8]}"
BOM = b"\xef\xbb\xbf"


def assert_shape(reply: dict[str, Any]) -> None:
    assert set(reply) == FIELDS, reply
    assert reply["status"] is None or reply["status"] in STATUSES, reply
    assert all(value != "" for value in reply.values()), reply


def request_count() -> int:
    with connect_as(HOST, int(PORT), NAME, "hap_agent", BASE / "tests") as conn:
        row = conn.execute("SELECT count(*) FROM hap.requests").fetchone()
    assert row is not None
    return int(row[0])


def orphan_count() -> int:
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        row = conn.execute("SELECT count(*) FROM hap.orphan_invocations").fetchone()
    assert row is not None
    return int(row[0])


async def test_c13_exactly_three_tools_with_closed_schemas() -> None:
    assert sorted(await list_mcp_tools(BASE / "mcp", HOST, PORT, NAME)) == [
        "execute_request",
        "get_request",
        "request_operation",
    ]
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        listed = await session.list_tools()
    assert len(listed.tools) == 3
    for tool in listed.tools:
        assert tool.inputSchema["additionalProperties"] is False, tool.name
        assert tool.inputSchema["required"], tool.name


async def test_c14_undeclared_input_is_rejected_without_effect() -> None:
    before_requests, before_orphans, before_counters = request_count(), orphan_count(), counters()
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        top = await call_tool(
            session,
            "request_operation",
            {"operation": "increment", "params": {"counter": "A"}, "extra": 1},
        )
        nested = await call_tool(
            session,
            "request_operation",
            {"operation": "increment", "params": {"counter": "A", "extra": 1}},
        )
    for reply in (top, nested):
        assert_shape(reply)
        assert reply["outcome"] == "rejected" and reply["reason"] == "invalid input", reply
    assert request_count() == before_requests
    assert orphan_count() == before_orphans + 2
    assert counters() == before_counters

    # Positive control: the same call without the extra key creates one pending request.
    request_id = await create("A")
    assert request_count() == before_requests + 1
    assert request_id


async def test_c17_configuration_error_does_not_reach_the_agent() -> None:
    bad_host = f"{MARK.lower()}.invalid"
    async with mcp_session(BASE / "mcp", bad_host, PORT, NAME) as session:
        result = await session.call_tool("get_request", {"request_id": str(uuid.uuid4())})
    text = result.content[0].text  # type: ignore[union-attr]
    reply = json.loads(text)
    assert_shape(reply)
    assert reply["outcome"] == "rejected" and reply["reason"] == "unavailable", reply
    assert MARK.lower() not in text.lower()
    assert not result.isError

    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        control = await call_tool(session, "get_request", {"request_id": str(uuid.uuid4())})
    assert_shape(control)
    assert control["reason"] == "request not found"


async def test_c17_replies_have_the_nine_fields_and_no_empty_strings() -> None:
    unknown_id = str(uuid.uuid4())
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        unknown = await call_tool(session, "get_request", {"request_id": unknown_id})
        malformed = await call_tool(session, "execute_request", {"request_id": f"{MARK}-bad"})
    pending_id = await create("B")
    async with mcp_session(BASE / "mcp", HOST, PORT, NAME) as session:
        pending = await call_tool(session, "execute_request", {"request_id": pending_id})
    for reply in (unknown, malformed, pending):
        assert_shape(reply)
    assert unknown["status"] is None and unknown["request_id"] == unknown_id
    assert malformed["status"] is None and malformed["request_id"] is None
    assert MARK not in json.dumps(malformed)
    assert pending["status"] == "pending" and pending["reason"] == "not approved"


# ---- C-18: raw bytes to a new server process -------------------------------------------------

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "bytes-test", "version": "1"},
    },
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
CREATE = {
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
        "name": "request_operation",
        "arguments": {"operation": "increment", "params": {"counter": "A"}},
    },
}


def line(message: dict[str, Any]) -> bytes:
    return json.dumps(message).encode("utf-8") + b"\n"


def run_raw(stream: bytes) -> tuple[int, list[dict[str, Any]], str]:
    """Send exactly ``stream`` to a new ``python -m hap.mcp_server`` and close stdin."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HAP_DB_HOST": HOST,
        "HAP_DB_PORT": PORT,
        "HAP_DB_NAME": NAME,
        "HAP_SECRET_DIR": str(BASE / "mcp"),
    }
    done = subprocess.run(
        [sys.executable, "-m", "hap.mcp_server"],
        input=stream,
        capture_output=True,
        env=env,
        timeout=120,
    )
    replies = []
    for raw in done.stdout.splitlines():
        try:
            replies.append(json.loads(raw))
        except ValueError:
            continue
    return done.returncode, replies, done.stderr.decode("utf-8", "replace")


def tool_names(replies: list[dict[str, Any]]) -> list[str]:
    listed = next(r for r in replies if r.get("id") == 2)
    return sorted(tool["name"] for tool in listed["result"]["tools"])


def test_c18_clean_stream_negotiates() -> None:
    code, replies, _ = run_raw(line(INITIALIZE) + line(INITIALIZED) + line(LIST_TOOLS))
    assert any(r.get("id") == 1 and "result" in r for r in replies)
    assert tool_names(replies) == ["execute_request", "get_request", "request_operation"]
    assert code == 0


def test_c18_one_bom_is_accepted() -> None:
    code, replies, _ = run_raw(BOM + line(INITIALIZE) + line(INITIALIZED) + line(LIST_TOOLS))
    assert any(r.get("id") == 1 and "result" in r for r in replies)
    assert tool_names(replies) == ["execute_request", "get_request", "request_operation"]
    assert code == 0


def assert_session_refused(stream: bytes) -> None:
    before = request_count()
    code, replies, err = run_raw(stream)
    assert code != 0
    assert not any("result" in r for r in replies), replies
    assert err.strip()
    assert request_count() == before


def test_c18_two_boms_end_the_session() -> None:
    assert_session_refused(BOM + BOM + line(INITIALIZE) + line(INITIALIZED) + line(CREATE))


def test_c18_junk_before_initialize_ends_the_session() -> None:
    assert_session_refused(b"junk" + line(INITIALIZE) + line(INITIALIZED) + line(CREATE))


def test_c18_junk_after_the_bom_ends_the_session() -> None:
    assert_session_refused(BOM + b"junk" + line(INITIALIZE) + line(INITIALIZED) + line(CREATE))
