"""Unit tests for the deadline on the database clock (H05). No database.

They approximate the behavior with a fake connection that records statements in order;
they cannot prove timing. The Núcleo's integration tests do that.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from hap.executor import create_request, execute_request
from hap.mcp_server.tools import handle_execute_request, handle_get_request
from tests.unit.test_persistence import (
    NOW,
    RID,
    FakeConn,
    decide_env,  # noqa: F401  (pytest fixture)
    make_config,
    run_decide,
)


def index_of(conn: FakeConn, needle: str) -> int:
    hits = [i for i, text in conn.statements() if needle in text]
    assert hits, f"no statement contains {needle!r}"
    return hits[0]


def test_creation_takes_both_timestamps_from_the_database(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    reply = create_request(conn, make_config(tmp_path), "increment", {"counter": "A"})  # type: ignore[arg-type]
    insert = next(
        e for e in conn.events if e[0] == "execute" and "INSERT INTO hap.requests" in e[1]
    )
    text = " ".join(insert[1].split())
    assert "clock_timestamp()" in text
    assert "RETURNING" in text
    assert not any(hasattr(p, "isoformat") for p in insert[2])
    assert reply["created_at"] == NOW.isoformat()
    assert reply["expires_at"] == conn.expires_at.isoformat()
    assert 90 in insert[2]


def test_authorizing_check_follows_all_locks_and_precedes_the_effect() -> None:
    conn = FakeConn("approved")
    execute_request(conn, RID)  # type: ignore[arg-type]
    texts = [text for _, text in conn.statements()]
    assert not any("SELECT NOW()" in t for t in texts)
    request_lock = index_of(conn, "hap.requests WHERE request_id = %s FOR UPDATE NOWAIT")
    approval_lock = index_of(conn, "FROM hap.approvals")
    resource_lock = index_of(conn, "FROM hap.resource")
    clock = index_of(conn, "clock_timestamp()")
    effect = index_of(conn, "UPDATE hap.resource")
    assert request_lock < approval_lock < resource_lock < clock < effect


def run_execute(tmp_path: Path, conn: FakeConn) -> dict[str, Any]:
    with patch("psycopg.connect", return_value=conn):
        return handle_execute_request(make_config(tmp_path), str(RID))


def test_exactly_at_the_deadline_there_is_no_effect(tmp_path: Path) -> None:
    conn = FakeConn("approved")
    conn.clock_now = conn.expires_at
    reply = run_execute(tmp_path, conn)
    assert not any("UPDATE hap.resource" in t for _, t in conn.statements())
    assert reply["status"] == "expired"
    assert reply["outcome"] == "rejected"
    assert reply["result"] is None
    assert any("UPDATE hap.requests" in t for _, t in conn.statements())
    assert len(conn.positions("commit")) == 1, "the expired record must be committed"


def test_one_microsecond_before_the_deadline_the_effect_applies(tmp_path: Path) -> None:
    conn = FakeConn("approved")
    conn.clock_now = conn.expires_at - timedelta(microseconds=1)
    reply = run_execute(tmp_path, conn)
    assert any("UPDATE hap.resource" in t for _, t in conn.statements())
    assert reply["status"] == "executed"


def test_get_request_expires_at_the_boundary(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    conn.clock_now = conn.expires_at
    with patch("psycopg.connect", return_value=conn):
        reply = handle_get_request(make_config(tmp_path), str(RID))
    assert any("clock_timestamp()" in t for _, t in conn.statements())
    updates = [e for e in conn.events if e[0] == "execute" and "UPDATE hap.requests" in e[1]]
    assert updates and "expired" in updates[0][2]
    assert reply["outcome"] == "read"


def test_decision_exactly_at_the_deadline_is_rejected(
    decide_env: None, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    conn = FakeConn("pending")
    conn.clock_now = conn.expires_at
    code = run_decide(conn)
    captured = capsys.readouterr()
    assert code != 0
    assert "expired" in captured.err
    assert captured.out == ""
    assert not any("INSERT INTO hap.approvals" in t for _, t in conn.statements())
    assert any("clock_timestamp()" in t for _, t in conn.statements())
    assert len(conn.positions("commit")) == 1


def test_decision_before_the_deadline_is_recorded(
    decide_env: None, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    conn = FakeConn("pending")
    conn.clock_now = conn.expires_at - timedelta(microseconds=1)
    assert run_decide(conn) == 0
    assert any("INSERT INTO hap.approvals" in t for _, t in conn.statements())
    assert json.loads(capsys.readouterr().out)["request_id"] == str(RID)
