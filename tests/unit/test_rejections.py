"""Unit tests for rejection history and uncertain outcomes (H06, H07). No database.

Real ``hap`` modules run against fake connections that record statements, commits and
rollbacks and can inject failures. The lost-commit case (indeterminate) is covered here
only; it is not simulated in the integration suite.
"""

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
from tests.unit.test_persistence import RID, FakeConn, make_config

NIL = "00000000-0000-0000-0000-000000000000"
LOST = psycopg.OperationalError("connection lost")


def run(tmp_path: Path, call: Any, *conns: FakeConn) -> dict[str, Any]:
    with patch("psycopg.connect", side_effect=list(conns)):
        reply = call(make_config(tmp_path))
    assert isinstance(reply, dict)
    return reply


def execute(c: Any) -> dict[str, Any]:
    return handle_execute_request(c, str(RID))


def read(c: Any) -> dict[str, Any]:
    return handle_get_request(c, str(RID))


def inserts(conn: FakeConn, table: str) -> list[tuple[Any, ...]]:
    return [
        e
        for e in conn.events
        if e[0] == "execute" and f"INSERT INTO {table}" in " ".join(e[1].split())
    ]


def committed_after_last_statement(conn: FakeConn) -> bool:
    commits = conn.positions("commit")
    return len(commits) == 1 and commits[0] > conn.statements()[-1][0]


# ---- H06: a rejection commits its record ------------------------------------------------


@pytest.mark.parametrize(
    ("status", "approval", "reason"),
    [
        ("pending", True, "not approved"),
        ("denied", True, "denied"),
        ("expired", True, "expired"),
        ("failed", True, "failed"),
        ("approved", False, "not approved"),
    ],
)
def test_rejection_commits_its_history_row(
    tmp_path: Path, status: str, approval: bool, reason: str
) -> None:
    conn = FakeConn(status)
    conn.approval = approval
    reply = run(tmp_path, execute, conn)
    assert reply["outcome"] == "rejected"
    assert reply["reason"] == reason
    assert reply["status"] == status
    history = inserts(conn, "hap.invocation_history")
    assert len(history) == 1
    assert "rejected" in history[0][2]
    assert committed_after_last_statement(conn)
    assert not conn.positions("rollback")


def test_pending_request_past_deadline_is_recorded_as_expired(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    conn.clock_now = conn.expires_at
    reply = run(tmp_path, execute, conn)
    assert reply["status"] == "expired"
    assert reply["outcome"] == "rejected"
    updates = [e for e in conn.events if e[0] == "execute" and "UPDATE hap.requests" in e[1]]
    assert updates and "expired" in updates[0][2]
    assert len(inserts(conn, "hap.invocation_history")) == 1
    assert committed_after_last_statement(conn)


@pytest.mark.parametrize("call", [execute, read])
def test_unknown_request_is_an_orphan_rejection(tmp_path: Path, call: Any) -> None:
    conn = FakeConn("pending")
    conn.exists = False
    reply = run(tmp_path, call, conn)
    assert reply["outcome"] == "rejected"
    assert reply["reason"] == "request not found"
    orphans = inserts(conn, "hap.orphan_invocations")
    assert len(orphans) == 1
    assert str(RID) in orphans[0][2]
    assert "rejected" in orphans[0][2]
    assert not inserts(conn, "hap.invocation_history")
    assert not inserts(conn, "hap.requests")
    assert committed_after_last_statement(conn)
    assert not conn.positions("rollback")


def test_malformed_request_id_is_recorded(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    with patch("psycopg.connect", side_effect=[conn]):
        reply = handle_get_request(make_config(tmp_path), "not-a-uuid")
    orphans = inserts(conn, "hap.orphan_invocations")
    assert len(orphans) == 1
    assert NIL in orphans[0][2]
    assert reply["outcome"] == "rejected"
    assert committed_after_last_statement(conn)


def test_invalid_request_operation_is_recorded_and_creates_nothing(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    with patch("psycopg.connect", side_effect=[conn]):
        reply = handle_request_operation(make_config(tmp_path), "no_such_op", {"x": 1})
    orphans = inserts(conn, "hap.orphan_invocations")
    assert len(orphans) == 1
    assert "no_such_op" in orphans[0][2]
    UUID(str(orphans[0][2][0]))
    assert not inserts(conn, "hap.requests")
    assert reply["outcome"] == "rejected"
    assert committed_after_last_statement(conn)


# ---- H07: contention is not absence -----------------------------------------------------


def test_lock_timeout_is_rolled_back_with_the_current_status(tmp_path: Path) -> None:
    locked = FakeConn("approved")
    locked.fail_on = [
        ("hap.requests WHERE request_id = %s FOR UPDATE", psycopg.errors.LockNotAvailable("x"))
    ]
    follow_up = FakeConn("approved")
    reply = run(tmp_path, execute, locked, follow_up)
    assert reply["outcome"] == "rolled_back"
    assert reply["status"] == "approved"
    assert reply["request_id"] == str(RID)
    assert not locked.positions("commit")
    assert locked.positions("rollback")
    assert not inserts(locked, "hap.orphan_invocations")
    assert not inserts(follow_up, "hap.orphan_invocations")
    history = inserts(follow_up, "hap.invocation_history")
    assert len(history) == 1 and "rolled_back" in history[0][2]
    assert committed_after_last_statement(follow_up)


def test_bounded_wait_replaces_nowait(tmp_path: Path) -> None:
    conn = FakeConn("approved")
    run(tmp_path, execute, conn)
    texts = [t for _, t in conn.statements()]
    assert not any("NOWAIT" in t for t in texts)
    timeout = next(i for i, t in conn.statements() if "set_config('lock_timeout'" in t)
    lock = next(
        i for i, t in conn.statements() if "hap.requests WHERE request_id = %s FOR UPDATE" in t
    )
    assert timeout < lock
    timeouts = [e for e in conn.events if e[0] == "execute" and "lock_timeout" in e[1]]
    assert timeouts[0][2] == ("3000ms",)


# ---- H07: errors are classified by phase ---------------------------------------------------


@pytest.mark.parametrize(
    ("status", "call", "needle"),
    [
        ("denied", execute, "INSERT INTO hap.invocation_history"),
        ("pending", read, "INSERT INTO hap.invocation_history"),
    ],
)
def test_failure_to_record_is_not_silenced(
    tmp_path: Path, status: str, call: Any, needle: str
) -> None:
    conn = FakeConn(status)
    conn.fail_on = [(needle, LOST)]
    reply = run(tmp_path, call, conn, FakeConn(status))
    assert reply["outcome"] == "rolled_back"
    assert reply["outcome"] != "rejected"
    assert not conn.positions("commit")
    assert conn.positions("rollback")


def test_failure_to_record_an_orphan_is_not_silenced(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    conn.exists = False
    conn.fail_on = [("INSERT INTO hap.orphan_invocations", LOST)]
    reply = run(tmp_path, read, conn, FakeConn("pending"))
    assert reply["outcome"] == "rolled_back"
    assert not conn.positions("commit")


def test_failure_before_commit_with_confirmed_rollback_is_rolled_back(tmp_path: Path) -> None:
    conn = FakeConn("approved")
    conn.fail_on = [("UPDATE hap.resource", LOST)]
    reply = run(tmp_path, execute, conn, FakeConn("approved"))
    assert reply["outcome"] == "rolled_back"
    assert reply["status"] == "approved"
    assert not conn.positions("commit")
    assert conn.positions("rollback")


@pytest.mark.parametrize("how", ["rollback_error", "broken"])
def test_unconfirmed_rollback_is_indeterminate(tmp_path: Path, how: str) -> None:
    conn = FakeConn("approved")
    conn.fail_on = [("UPDATE hap.resource", LOST)]
    if how == "rollback_error":
        conn.rollback_error = LOST
    else:
        conn.broken = True
    reply = run(tmp_path, execute, conn)
    assert reply["outcome"] == "indeterminate"
    assert reply["status"] is None
    assert "get_request" in reply["reason"]
    assert reply["request_id"] == str(RID)
    assert not conn.positions("commit")


def test_connection_lost_during_commit_is_indeterminate(tmp_path: Path) -> None:
    conn = FakeConn("approved", commit_error=LOST)
    reply = run(tmp_path, execute, conn)
    assert reply["outcome"] == "indeterminate"
    assert reply["status"] is None


def test_creation_rollback_is_rolled_back_without_status_or_id(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    conn.fail_on = [("INSERT INTO hap.requests", LOST)]
    with patch("psycopg.connect", side_effect=[conn]):
        reply = handle_request_operation(make_config(tmp_path), "increment", {"counter": "A"})
    assert reply["outcome"] == "rolled_back"
    assert reply["request_id"] is None
    assert reply["status"] is None
    assert not conn.positions("commit")
