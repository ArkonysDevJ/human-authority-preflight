"""Unit tests for the bounded follow-up record (C-10, DN-36). No database.

The fake connections cannot show a row lock, so these tests check what the real code asks
for (a lock bound set before the first write) and how it replies when the follow-up fails.
"""

from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
import pytest

from hap.mcp_server.tools import handle_execute_request
from tests.unit.test_persistence import RID, FakeConn, make_config
from tests.unit.test_rejections import execute, inserts, read, run

NOT_RECORDED = "rolled back; invocation not recorded"
REQUEST_LOCK = "hap.requests WHERE request_id = %s FOR UPDATE"
HISTORY_INSERT = "INSERT INTO hap.invocation_history"
LOCK = psycopg.errors.LockNotAvailable("lock timeout")
LOST = psycopg.OperationalError("connection lost")


def timed_out_first_transaction() -> FakeConn:
    conn = FakeConn("approved")
    conn.fail_on = [(REQUEST_LOCK, LOCK)]
    return conn


def test_follow_up_sets_a_lock_bound_before_its_first_write(tmp_path: Path) -> None:
    follow_up = FakeConn("approved")
    run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    bounds = [
        i
        for i, e in enumerate(follow_up.events)
        if e[0] == "execute" and "set_config('lock_timeout'" in e[1]
    ]
    writes = [
        i
        for i, e in enumerate(follow_up.events)
        if e[0] == "execute" and ("INSERT" in e[1] or "UPDATE" in e[1])
    ]
    assert len(bounds) == 1
    assert writes and bounds[0] < writes[0]
    assert follow_up.events[bounds[0]][2] == ("2000ms",)


def test_follow_up_bound_also_covers_the_orphan_write(tmp_path: Path) -> None:
    follow_up = FakeConn("approved")
    follow_up.exists = False
    run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    bound = next(i for i, e in enumerate(follow_up.events) if "lock_timeout" in str(e[1:2]))
    orphan = next(
        i
        for i, e in enumerate(follow_up.events)
        if e[0] == "execute" and "orphan_invocations" in e[1]
    )
    assert bound < orphan


@pytest.mark.parametrize(
    ("error", "label"),
    [
        (LOCK, "lock timeout"),
        (LOST, "connection lost"),
        (psycopg.errors.QueryCanceled("c"), "cancel"),
    ],
)
def test_failed_follow_up_write_keeps_rolled_back_and_reports_what_was_read(
    tmp_path: Path, error: Exception, label: str
) -> None:
    follow_up = FakeConn("approved")
    follow_up.fail_on = [(HISTORY_INSERT, error)]
    reply = run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    assert reply["outcome"] == "rolled_back", label
    assert reply["reason"] == NOT_RECORDED
    assert reply["request_id"] == str(RID)
    assert reply["status"] == "approved", "the status read before the write failed"
    assert not follow_up.positions("commit"), "nothing may be committed"
    assert not inserts(follow_up, "hap.invocation_history") or follow_up.positions("rollback")


def test_follow_up_that_cannot_read_reports_a_null_status(tmp_path: Path) -> None:
    follow_up = FakeConn("approved")
    follow_up.fail_on = [("SELECT status, operation FROM hap.requests", LOCK)]
    reply = run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    assert reply["outcome"] == "rolled_back"
    assert reply["reason"] == NOT_RECORDED
    assert reply["status"] is None
    assert reply["request_id"] == str(RID)


def test_follow_up_commit_failure_never_changes_the_outcome(tmp_path: Path) -> None:
    follow_up = FakeConn("approved", commit_error=LOST)
    reply = run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    assert reply["outcome"] == "rolled_back"
    assert reply["reason"] == NOT_RECORDED
    assert reply["status"] in ("approved", None)


def test_unavailable_follow_up_connection_never_changes_the_outcome(tmp_path: Path) -> None:
    first = timed_out_first_transaction()
    with patch("psycopg.connect", side_effect=[first, LOST]):
        reply = handle_execute_request(make_config(tmp_path), str(RID))
    assert reply["outcome"] == "rolled_back"
    assert reply["reason"] == NOT_RECORDED
    assert reply["status"] is None


def test_recorded_follow_up_keeps_the_plain_reason(tmp_path: Path) -> None:
    follow_up = FakeConn("approved")
    reply = run(tmp_path, execute, timed_out_first_transaction(), follow_up)
    assert reply["reason"] == "rolled back"
    assert len(inserts(follow_up, "hap.invocation_history")) == 1
    assert len(follow_up.positions("commit")) == 1


@pytest.mark.parametrize("call", [execute, read])
def test_no_reply_after_a_confirmed_rollback_is_anything_but_rolled_back(
    tmp_path: Path, call: Any
) -> None:
    first = FakeConn("approved")
    first.fail_on = [(REQUEST_LOCK, LOCK)] if call is execute else [("FROM hap.requests", LOCK)]
    follow_up = FakeConn("approved")
    follow_up.fail_on = [(HISTORY_INSERT, LOCK)]
    reply = run(tmp_path, call, first, follow_up)
    assert reply["outcome"] == "rolled_back"
    assert reply["outcome"] not in ("rejected", "indeterminate")
