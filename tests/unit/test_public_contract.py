"""Unit tests for the public contract (H10, H11). No database.

Real ``hap`` modules run against fake connections. Every reply path is checked for the
nine-field shape and the closed list of reasons.
"""

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
import pytest

from hap.decide.main import decide
from hap.mcp_server import main as server
from hap.mcp_server import tools
from hap.models import REASONS
from tests.unit.helpers import base_env, write_secrets
from tests.unit.test_persistence import RID, FakeConn, decision_doc, make_config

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
CLOSED_REASONS = {
    "not approved",
    "denied",
    "expired",
    "failed",
    "request not found",
    "invalid request id",
    "invalid input",
    "rolled back",
    "rolled back; invocation not recorded",
    "indeterminate: read the request with get_request",
    "unavailable",
}
MARK = "SYNTH-MARKER-7f3a"
LOST = psycopg.OperationalError("connection lost")
ROLLED = psycopg.errors.SerializationFailure("conflict")


def assert_shape(reply: dict[str, Any]) -> None:
    assert set(reply) == FIELDS, sorted(set(reply) ^ FIELDS)
    assert reply["status"] is None or reply["status"] in STATUSES, reply["status"]
    assert reply["reason"] is None or reply["reason"] in CLOSED_REASONS, reply["reason"]
    for key, value in reply.items():
        assert value != "", f"{key} is an empty string"
    assert reply["outcome"]
    if reply["outcome"] in ("created", "read", "executed", "replayed", "approved", "denied"):
        assert reply["reason"] is None


def call(tmp: Path, name: str, arguments: Any, *conns: FakeConn) -> dict[str, Any]:
    with patch("psycopg.connect", side_effect=list(conns)):
        return tools.handle_tool_call(make_config(tmp), name, arguments)


def orphans(conn: FakeConn) -> list[tuple[Any, ...]]:
    return [
        e
        for e in conn.events
        if e[0] == "execute" and "INSERT INTO hap.orphan_invocations" in " ".join(e[1].split())
    ]


def test_the_reason_list_is_closed_and_complete() -> None:
    assert set(REASONS) == CLOSED_REASONS


# ---- H10: closed input -----------------------------------------------------------------------

INVALID = [
    ("request_operation", {"operation": "increment", "params": {"counter": "A"}, "extra": 1}),
    ("request_operation", {"operation": "increment"}),
    ("request_operation", {"params": {"counter": "A"}}),
    ("request_operation", {"operation": 5, "params": {"counter": "A"}}),
    ("request_operation", {"operation": "increment", "params": [1]}),
    ("request_operation", {}),
    ("get_request", {"request_id": str(RID), "x": 1}),
    ("get_request", {}),
    ("get_request", {"request_id": 5}),
    ("execute_request", {"request_id": str(RID), "x": 1}),
    ("execute_request", {}),
    ("execute_request", {"request_id": None}),
    ("execute_request", "not an object"),
    ("execute_request", None),
]


@pytest.mark.parametrize(("name", "arguments"), INVALID)
def test_invalid_arguments_are_rejected_recorded_and_have_no_effect(
    tmp_path: Path, name: str, arguments: Any
) -> None:
    conn = FakeConn("pending")
    reply = call(tmp_path, name, arguments, conn)
    assert_shape(reply)
    assert reply["outcome"] == "rejected"
    assert reply["reason"] == "invalid input"
    assert reply["status"] is None
    assert reply["request_id"] is None
    assert len(orphans(conn)) == 1
    texts = [t for _, t in conn.statements()]
    assert not any("INSERT INTO hap.requests" in t for t in texts)
    assert not any("FROM hap.requests" in t for t in texts)
    assert not any("UPDATE" in t for t in texts)
    assert len(conn.positions("commit")) == 1
    assert not conn.positions("rollback")


def test_valid_controls_still_work(tmp_path: Path) -> None:
    created = call(
        tmp_path,
        "request_operation",
        {"operation": "increment", "params": {"counter": "A"}},
        FakeConn("pending"),
    )
    assert_shape(created)
    assert created["outcome"] == "created" and created["status"] == "pending"
    read = call(tmp_path, "get_request", {"request_id": str(RID)}, FakeConn("pending"))
    assert_shape(read)
    assert read["outcome"] == "read"


def test_unknown_tool_is_rejected_without_a_connection(tmp_path: Path) -> None:
    with patch("psycopg.connect", side_effect=AssertionError("must not connect")):
        reply = tools.handle_tool_call(make_config(tmp_path), "drop_tables", {})
    assert_shape(reply)
    assert reply["reason"] == "invalid input"


def test_published_schemas_come_from_the_enforced_ones() -> None:
    published = {tool.name: tool.inputSchema for tool in asyncio.run(server.list_tools())}
    assert set(published) == {"request_operation", "get_request", "execute_request"}
    assert set(tools.TOOL_SCHEMAS) == set(published)
    for name, schema in published.items():
        assert schema == tools.TOOL_SCHEMAS[name]
        assert schema["additionalProperties"] is False
    # One source: changing the enforced schema changes the published one. (The SDK model
    # copies the dict, so object identity cannot be asserted on the published value.)
    changed = {**tools.TOOL_SCHEMAS["get_request"], "description": "single source"}
    with patch.dict(tools.TOOL_SCHEMAS, {"get_request": changed}):
        again = {tool.name: tool.inputSchema for tool in asyncio.run(server.list_tools())}
    assert again["get_request"]["description"] == "single source"


# ---- H11: one reply shape --------------------------------------------------------------------


def missing() -> FakeConn:
    conn = FakeConn("pending")
    conn.exists = False
    return conn


def failing(status: str, error: Exception, needle: str) -> FakeConn:
    conn = FakeConn(status)
    conn.fail_on = [(needle, error)]
    return conn


SCENARIOS: dict[str, Any] = {
    "create": lambda t: call(
        t,
        "request_operation",
        {"operation": "increment", "params": {"counter": "A"}},
        FakeConn("pending"),
    ),
    "create invalid operation": lambda t: call(
        t, "request_operation", {"operation": "nope", "params": {}}, FakeConn("pending")
    ),
    "create rolled back": lambda t: call(
        t,
        "request_operation",
        {"operation": "increment", "params": {"counter": "A"}},
        failing("pending", ROLLED, "INSERT INTO hap.requests"),
    ),
    "create indeterminate": lambda t: call(
        t,
        "request_operation",
        {"operation": "increment", "params": {"counter": "A"}},
        FakeConn("pending", commit_error=LOST),
    ),
    "get": lambda t: call(t, "get_request", {"request_id": str(RID)}, FakeConn("pending")),
    "get unknown": lambda t: call(t, "get_request", {"request_id": str(RID)}, missing()),
    "get malformed": lambda t: call(
        t, "get_request", {"request_id": f"{MARK}-x"}, FakeConn("pending")
    ),
    "get rolled back": lambda t: call(
        t,
        "get_request",
        {"request_id": str(RID)},
        FakeConn("pending", commit_error=ROLLED),
        FakeConn("pending"),
    ),
    "execute pending": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, FakeConn("pending")
    ),
    "execute denied": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, FakeConn("denied")
    ),
    "execute executed": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, FakeConn("approved")
    ),
    "execute replay": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, FakeConn("executed")
    ),
    "execute unknown": lambda t: call(t, "execute_request", {"request_id": str(RID)}, missing()),
    "execute no approval": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, _no_approval()
    ),
    "execute rolled back": lambda t: call(
        t,
        "execute_request",
        {"request_id": str(RID)},
        FakeConn("approved", commit_error=ROLLED),
        FakeConn("approved"),
    ),
    "execute indeterminate": lambda t: call(
        t, "execute_request", {"request_id": str(RID)}, FakeConn("approved", commit_error=LOST)
    ),
    "execute database down": lambda t: _down(t),
}


def _no_approval() -> FakeConn:
    conn = FakeConn("approved")
    conn.approval = False
    return conn


def _down(tmp: Path) -> dict[str, Any]:
    with patch("psycopg.connect", side_effect=psycopg.OperationalError(f"host {MARK}")):
        return tools.handle_tool_call(make_config(tmp), "execute_request", {"request_id": str(RID)})


@pytest.mark.parametrize("scenario", list(SCENARIOS))
def test_every_reply_has_the_nine_fields(tmp_path: Path, scenario: str) -> None:
    reply = SCENARIOS[scenario](tmp_path)
    assert_shape(reply)
    assert MARK not in json.dumps(reply)


def test_specific_reply_values(tmp_path: Path) -> None:
    unknown = SCENARIOS["get unknown"](tmp_path)
    assert unknown["request_id"] == str(RID)
    assert unknown["status"] is None
    assert unknown["reason"] == "request not found"

    malformed = SCENARIOS["get malformed"](tmp_path)
    assert malformed["request_id"] is None
    assert malformed["reason"] == "invalid request id"
    assert MARK not in json.dumps(malformed)

    pending = SCENARIOS["execute pending"](tmp_path)
    assert pending["status"] == "pending"
    assert pending["outcome"] == "rejected"
    assert pending["reason"] == "not approved"

    assert SCENARIOS["execute denied"](tmp_path)["reason"] == "denied"
    assert SCENARIOS["execute no approval"](tmp_path)["reason"] == "not approved"

    created_rb = SCENARIOS["create rolled back"](tmp_path)
    assert created_rb["outcome"] == "rolled_back"
    assert created_rb["request_id"] is None and created_rb["status"] is None
    assert created_rb["reason"] == "rolled back"

    indeterminate = SCENARIOS["create indeterminate"](tmp_path)
    assert indeterminate["outcome"] == "indeterminate"
    assert indeterminate["status"] is None
    assert indeterminate["request_id"] is not None
    assert indeterminate["reason"] == "indeterminate: read the request with get_request"

    down = SCENARIOS["execute database down"](tmp_path)
    assert down["outcome"] == "rejected"
    assert down["reason"] == "unavailable"


# ---- H11: configuration errors never reach the reply -------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        ValueError(f"bad value {MARK} at /srv/{MARK}/secrets"),
        OSError(f"cannot read C:\\{MARK}\\file"),
    ],
)
def test_configuration_error_in_a_call_is_unavailable_and_not_echoed(
    error: Exception, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    with patch.object(server, "load_config", side_effect=error):
        result = asyncio.run(server.call_tool("get_request", {"request_id": str(RID)}))
    assert len(result) == 1
    text = result[0].text
    reply = json.loads(text)
    assert_shape(reply)
    assert reply["outcome"] == "rejected"
    assert reply["reason"] == "unavailable"
    assert MARK not in text
    logged = caplog.text + capsys.readouterr().err
    assert type(error).__name__ in logged
    assert MARK not in logged


def test_unexpected_failure_in_dispatch_is_unavailable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    with patch.object(server, "load_config"):
        with patch.object(server, "handle_tool_call", side_effect=RuntimeError(MARK)):
            result = asyncio.run(server.call_tool("get_request", {"request_id": str(RID)}))
    reply = json.loads(result[0].text)
    assert_shape(reply)
    assert reply["reason"] == "unavailable"
    assert MARK not in result[0].text
    assert MARK not in caplog.text


# ---- H11: hap.decide prints the same shape -------------------------------------------------------


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write_secrets(tmp_path, {"hap_decider": "pw"})
    for key, value in base_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    return tmp_path


def run_decide(argv: list[str], conn: FakeConn | None = None) -> int:
    with patch.object(sys, "argv", ["hap.decide", *argv]):
        with patch("psycopg.connect", return_value=conn or FakeConn("pending")):
            return decide()


def parse(capsys: pytest.CaptureFixture[str], stream: str) -> dict[str, Any]:
    captured = capsys.readouterr()
    text = captured.out if stream == "out" else captured.err
    other = captured.err if stream == "out" else captured.out
    assert other == ""
    reply = json.loads(text)
    assert_shape(reply)
    return reply  # type: ignore[no-any-return]


def test_decide_recorded_prints_the_shape_on_stdout(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = FakeConn("pending")
    conn.decision = decision_doc("approved")
    assert run_decide(["approve", str(RID)], conn) == 0
    reply = parse(capsys, "out")
    assert reply["status"] == "approved" and reply["reason"] is None


@pytest.mark.parametrize(
    ("doc", "status", "reason"),
    [
        (decision_doc("expired", "rejected", "expired"), "expired", "expired"),
        (decision_doc("denied", "rejected", "not pending"), "denied", "denied"),
        (decision_doc("failed", "rejected", "not pending"), "failed", "failed"),
        (decision_doc("approved", "rejected", "not pending"), "approved", "invalid input"),
        (decision_doc("executed", "rejected", "not pending"), "executed", "invalid input"),
        (
            {"decision": "rejected", "reason": "request not found", "request": None},
            None,
            "request not found",
        ),
    ],
)
def test_decide_rejections_print_the_shape_on_stderr(
    env: Path,
    capsys: pytest.CaptureFixture[str],
    doc: dict[str, Any],
    status: str | None,
    reason: str,
) -> None:
    conn = FakeConn("pending")
    conn.decision = doc
    assert run_decide(["approve", str(RID)], conn) == 1
    reply = parse(capsys, "err")
    assert reply["status"] == status
    assert reply["reason"] == reason
    assert reply["outcome"] == "rejected"
    assert reply["request_id"] == str(RID)


def test_decide_failures_print_the_shape(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for argv, reason, request_id in [
        ([], "invalid input", None),
        (["approve"], "invalid input", None),
        (["maybe", str(RID)], "invalid input", None),
        (["approve", f"{MARK}-not-a-uuid"], "invalid request id", None),
    ]:
        assert run_decide(argv) == 1
        reply = parse(capsys, "err")
        assert reply["reason"] == reason
        assert reply["request_id"] == request_id
        assert reply["outcome"] == "rejected"
        assert MARK not in json.dumps(reply)


def test_decide_database_and_commit_failures_print_the_shape(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_decide(["approve", str(RID)], FakeConn("pending", commit_error=ROLLED)) == 1
    reply = parse(capsys, "err")
    assert reply["outcome"] == "rolled_back" and reply["reason"] == "rolled back"
    assert reply["status"] == "pending"

    assert run_decide(["approve", str(RID)], FakeConn("pending", commit_error=LOST)) == 1
    reply = parse(capsys, "err")
    assert reply["outcome"] == "indeterminate" and reply["status"] is None

    down = FakeConn("pending")
    down.fail_on = [("hap.decide_request", psycopg.errors.UndefinedFunction(MARK))]
    assert run_decide(["approve", str(RID)], down) == 1
    reply = parse(capsys, "err")
    assert reply["reason"] in ("rolled back", "unavailable")
    assert MARK not in json.dumps(reply)


def test_decide_configuration_error_prints_the_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key, value in base_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("HAP_SECRET_DIR", str(tmp_path / MARK))
    assert run_decide(["approve", str(RID)]) == 1
    reply = parse(capsys, "err")
    assert reply["outcome"] == "rejected"
    assert reply["reason"] == "unavailable"
    assert MARK not in json.dumps(reply)
