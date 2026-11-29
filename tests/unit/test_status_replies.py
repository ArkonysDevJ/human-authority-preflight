"""Unit tests for reply statuses after a failed commit (DN-18). No database."""

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID

import psycopg
import pytest

from hap.mcp_server.tools import (
    handle_execute_request,
    handle_get_request,
    handle_request_operation,
)
from tests.unit.test_persistence import (
    RID,
    FakeConn,
    decide_env,  # noqa: F401  (pytest fixture)
    make_config,
    run_decide,
)

LOST = psycopg.OperationalError("connection lost")
ROLLED = psycopg.errors.SerializationFailure("conflict")


def run(tmp_path: Path, conn: FakeConn, call: Any) -> dict[str, Any]:
    with patch("psycopg.connect", return_value=conn):
        reply = call(make_config(tmp_path))
    assert isinstance(reply, dict)
    return reply


def execute(c: Any) -> dict[str, Any]:
    return handle_execute_request(c, str(RID))


def read(c: Any) -> dict[str, Any]:
    return handle_get_request(c, str(RID))


def create(c: Any) -> dict[str, Any]:
    return handle_request_operation(c, "increment", {"counter": "A"})


def test_execute_rollback_reports_approved(tmp_path: Path) -> None:
    reply = run(tmp_path, FakeConn("approved", ROLLED), execute)
    assert reply["status"] == "approved"
    assert reply["outcome"] == "rolled_back"
    assert reply["request_id"] == str(RID)


def test_replay_rollback_reports_executed(tmp_path: Path) -> None:
    reply = run(tmp_path, FakeConn("executed", ROLLED), execute)
    assert reply["status"] == "executed"
    assert reply["outcome"] == "rolled_back"


@pytest.mark.parametrize("call", [execute, read])
def test_indeterminate_has_null_status_and_the_request_id(tmp_path: Path, call: Any) -> None:
    status = "approved" if call is execute else "pending"
    reply = run(tmp_path, FakeConn(status, LOST), call)
    assert reply["status"] is None
    assert reply["outcome"] == "indeterminate"
    assert reply["request_id"] == str(RID)
    assert "get_request" in reply["reason"]
    assert reply["result"] is None


def test_read_rollback_makes_no_status_claim(tmp_path: Path) -> None:
    reply = run(tmp_path, FakeConn("pending", ROLLED), read)
    assert reply["status"] is None
    assert reply["outcome"] == "rolled_back"


def test_creation_indeterminate_returns_the_generated_request_id(tmp_path: Path) -> None:
    conn = FakeConn("pending", LOST)
    reply = run(tmp_path, conn, create)
    assert reply["status"] is None
    assert reply["outcome"] == "indeterminate"
    assert "get_request" in reply["reason"]
    UUID(reply["request_id"])
    insert = next(
        e for e in conn.events if e[0] == "execute" and "INSERT INTO hap.requests" in e[1]
    )
    assert reply["request_id"] in insert[2]


def test_creation_rollback_is_rolled_back_without_request_id(tmp_path: Path) -> None:
    reply = run(tmp_path, FakeConn("pending", ROLLED), create)
    assert reply["status"] is None
    assert reply["outcome"] == "rolled_back"
    assert reply["request_id"] is None
    assert reply["reason"]
    assert "SQLSTATE" not in json.dumps(reply)


def test_decide_rollback_reports_pending(
    decide_env: None, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    code = run_decide(FakeConn("pending", ROLLED))
    captured = capsys.readouterr()
    reply = json.loads(captured.err)
    assert code != 0
    assert captured.out == ""
    assert reply["status"] == "pending"
    assert reply["outcome"] == "rolled_back"
    assert reply["request_id"] == str(RID)


def test_decide_indeterminate_has_null_status(
    decide_env: None, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    code = run_decide(FakeConn("pending", LOST))
    captured = capsys.readouterr()
    reply = json.loads(captured.err)
    assert code != 0
    assert captured.out == ""
    assert reply["status"] is None
    assert reply["outcome"] == "indeterminate"
    assert reply["request_id"] == str(RID)
    assert "get_request" in reply["reason"]
