"""Unit tests for durable persistence (H03, H04). No database.

The real ``hap`` modules run against a fake connection that records what it receives.
"""

import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID

import psycopg
import pytest
from psycopg import IsolationLevel, pq
from psycopg.types.json import Jsonb

from hap.config import Config, DatabaseConfig
from hap.decide.main import decide
from hap.executor import create_request, execute_request
from hap.mcp_server.tools import (
    handle_execute_request,
    handle_get_request,
    handle_request_operation,
)
from tests.unit.helpers import write_secrets

RID = UUID("11111111-1111-1111-1111-111111111111")
NOW = datetime.now(UTC)
SUCCESS_OUTCOMES = {"created", "read", "executed", "approved", "denied"}


def request_row(status: str) -> dict[str, Any]:
    return {
        "request_id": RID,
        "operation": "increment",
        "params": {"counter": "A"},
        "target": "A",
        "status": status,
        "created_at": NOW,
        "expires_at": NOW + timedelta(seconds=90),
        "result": None,
        "outcome": "created",
    }


def decision_doc(
    status: str = "approved", decision: str = "recorded", reason: str | None = None
) -> dict[str, Any]:
    """The document returned by hap.decide_request."""
    return {
        "decision": decision,
        "reason": reason,
        "request": {
            "request_id": str(RID),
            "operation": "increment",
            "params": {"counter": "A"},
            "status": status,
            "created_at": NOW.isoformat(),
            "expires_at": (NOW + timedelta(seconds=90)).isoformat(),
            "result": None,
            "outcome": status,
        },
    }


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self.conn = conn
        self.rowcount = 1
        self.rows: list[dict[str, Any]] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, query: str, params: Any = None) -> None:
        self.conn.events.append(("execute", query, params))
        normalized = " ".join(query.split())
        for needle, error in self.conn.fail_on:
            if needle in normalized:
                raise error
        self.rows = self.conn.rows_for(query)

    def fetchall(self) -> list[dict[str, Any]]:
        return self.rows


class FakeConn:
    """Records statements, isolation changes, commits and rollbacks."""

    def __init__(self, status: str, commit_error: Exception | None = None) -> None:
        self.events: list[tuple[Any, ...]] = []
        self.status = status
        self.commit_error = commit_error
        self.on_commit: Callable[[], None] | None = None
        self.decision: dict[str, Any] = decision_doc()
        self.exists = True
        self.approval = True
        self.fail_on: list[tuple[str, Exception]] = []
        self.rollback_error: Exception | None = None
        self.clock_now: datetime = NOW
        self.expires_at: datetime = NOW + timedelta(seconds=90)
        self.info = SimpleNamespace(transaction_status=pq.TransactionStatus.IDLE)
        self.closed = False
        self.broken = False
        self._isolation: Any = None

    @property
    def isolation_level(self) -> Any:
        return self._isolation

    @isolation_level.setter
    def isolation_level(self, value: Any) -> None:
        self._isolation = value
        self.events.append(("isolation", value))

    def rows_for(self, query: str) -> list[dict[str, Any]]:
        q = " ".join(query.split())
        if "hap.decide_request" in q:
            return [{"decision": self.decision}]
        if "INSERT INTO hap.requests" in q:
            return [{"created_at": NOW, "expires_at": self.expires_at}]
        if "SELECT NOW()" in q or "SELECT clock_timestamp()" in q:
            return [{"now": self.clock_now}]
        if q.startswith("SELECT status, operation FROM hap.requests"):
            return [{"status": self.status, "operation": "increment"}] if self.exists else []
        if q.startswith("SELECT * FROM hap.requests"):
            if not self.exists:
                return []
            row = request_row(self.status)
            row["expires_at"] = self.expires_at
            return [row]
        if "FROM hap.approvals" in q:
            if not self.approval:
                return []
            return [{"approval_id": RID, "approved": True}]
        if "FROM hap.resource" in q:
            return [{"counter_name": "A", "counter_value": 4}]
        return []

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def transaction(self) -> Any:
        from contextlib import nullcontext

        self.events.append(("savepoint_block",))
        return nullcontext()

    def commit(self) -> None:
        self.events.append(("commit",))
        if self.on_commit:
            self.on_commit()
        if self.commit_error:
            raise self.commit_error

    def rollback(self) -> None:
        self.events.append(("rollback",))
        if self.rollback_error:
            raise self.rollback_error

    def close(self) -> None:
        self.closed = True

    # helpers
    def statements(self) -> list[tuple[int, str]]:
        return [(i, " ".join(e[1].split())) for i, e in enumerate(self.events) if e[0] == "execute"]

    def positions(self, kind: str) -> list[int]:
        return [i for i, e in enumerate(self.events) if e[0] == kind]


def make_config(tmp_path: Path) -> Config:
    write_secrets(tmp_path, {"hap_executor": "pw"})
    return Config(
        database=DatabaseConfig(host="h", port=5432, name="n", secret_dir=tmp_path),
        request_ttl_seconds=90,
    )


CALLS: dict[str, tuple[str, str, Callable[[Config], dict[str, Any]]]] = {
    "create": (
        "pending",
        "created",
        lambda c: handle_request_operation(c, "increment", {"counter": "A"}),
    ),
    "read": ("pending", "read", lambda c: handle_get_request(c, str(RID))),
    "execute": ("approved", "executed", lambda c: handle_execute_request(c, str(RID))),
}


# ---- H04: JSONB ---------------------------------------------------------------------------


def test_create_request_writes_params_as_jsonb(tmp_path: Path) -> None:
    conn = FakeConn("pending")
    create_request(conn, make_config(tmp_path), "increment", {"counter": "A"})  # type: ignore[arg-type]
    insert = next(
        e for e in conn.events if e[0] == "execute" and "INSERT INTO hap.requests" in e[1]
    )
    adapted = [p for p in insert[2] if isinstance(p, Jsonb)]
    assert len(adapted) == 1
    assert adapted[0].obj == {"counter": "A"}
    assert not any(isinstance(p, dict) for p in insert[2])


def test_execute_request_writes_result_as_jsonb() -> None:
    conn = FakeConn("approved")
    execute_request(conn, RID)  # type: ignore[arg-type]
    update = next(
        e
        for e in conn.events
        if e[0] == "execute" and "UPDATE hap.requests" in e[1] and "result" in e[1]
    )
    adapted = [p for p in update[2] if isinstance(p, Jsonb)]
    assert len(adapted) == 1
    assert adapted[0].obj == {"counter": "A", "new_value": 5}
    assert not any(isinstance(p, dict) for p in update[2])


# ---- H03: one owner of the commit -----------------------------------------------------------


@pytest.mark.parametrize("case", list(CALLS))
def test_isolation_before_statements_and_single_commit_after_them(
    tmp_path: Path, case: str
) -> None:
    status, outcome, call = CALLS[case]
    conn = FakeConn(status)
    with patch("psycopg.connect", return_value=conn):
        reply = call(make_config(tmp_path))
    assert reply["outcome"] == outcome
    isolation = conn.positions("isolation")
    commits = conn.positions("commit")
    statements = conn.statements()
    assert len(isolation) == 1
    assert isolation[0] < statements[0][0]
    expected = IsolationLevel.SERIALIZABLE if case == "execute" else IsolationLevel.READ_COMMITTED
    assert conn.events[isolation[0]][1] == expected
    assert not any(text.upper().startswith("SET ") for _, text in statements)
    assert not conn.positions("savepoint_block")
    assert len(commits) == 1
    assert commits[0] > statements[-1][0]
    assert not conn.positions("rollback")


@pytest.mark.parametrize("case", list(CALLS))
def test_commit_failure_with_unknown_result_is_indeterminate(tmp_path: Path, case: str) -> None:
    status, _, call = CALLS[case]
    conn = FakeConn(status, commit_error=psycopg.OperationalError("connection lost"))
    with patch("psycopg.connect", return_value=conn):
        reply = call(make_config(tmp_path))
    assert conn.positions("commit")
    assert reply["outcome"] == "indeterminate"
    assert "get_request" in reply["reason"]
    assert reply["status"] not in {"pending", "approved", "executed", "denied", "expired"}
    assert reply["result"] is None


@pytest.mark.parametrize("case", list(CALLS))
def test_commit_rejected_by_database_is_rolled_back(tmp_path: Path, case: str) -> None:
    status, _, call = CALLS[case]
    conn = FakeConn(status, commit_error=psycopg.errors.SerializationFailure("conflict"))
    with patch("psycopg.connect", return_value=conn):
        reply = call(make_config(tmp_path))
    assert conn.positions("commit")
    assert conn.positions("rollback")
    # DN-32: a confirmed rollback of creation is rolled_back, with no request id.
    assert reply["outcome"] == "rolled_back"
    # DN-18: execute reports the prior status; creation and reads make no claim.
    assert reply["status"] == ("approved" if case == "execute" else None)
    assert reply["result"] is None


@pytest.mark.parametrize("case", ["create", "read"])
def test_error_before_commit_rolls_back_and_never_commits(tmp_path: Path, case: str) -> None:
    status, _, call = CALLS[case]
    conn = FakeConn(status)
    conn.rows_for = lambda q: (_ for _ in ()).throw(psycopg.OperationalError("down"))  # type: ignore[method-assign]
    with patch("psycopg.connect", side_effect=[conn, FakeConn(status)]):
        reply = call(make_config(tmp_path))
    # A confirmed rollback before commit is rolled_back, creation included (DN-32).
    assert reply["outcome"] == "rolled_back"
    assert not conn.positions("commit")
    assert conn.positions("rollback")


# ---- H03: decide ----------------------------------------------------------------------------


def run_decide(conn: FakeConn, action: str = "approve") -> int:
    with patch.object(sys, "argv", ["hap.decide", action, str(RID)]):
        with patch("psycopg.connect", return_value=conn):
            return decide()


@pytest.fixture
def decide_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_secrets(tmp_path, {"hap_decider": "pw"})
    for key, value in {
        "HAP_DB_HOST": "h",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "n",
        "HAP_SECRET_DIR": str(tmp_path),
    }.items():
        monkeypatch.setenv(key, value)


def test_decide_prints_only_after_commit(
    decide_env: None, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = FakeConn("pending")
    seen: list[str] = []
    conn.on_commit = lambda: seen.append(capsys.readouterr().out)
    code = run_decide(conn)
    out = capsys.readouterr().out
    assert code == 0
    assert seen == [""]
    assert json.loads(out)["request_id"] == str(RID)
    isolation = conn.positions("isolation")
    assert len(isolation) == 1
    assert isolation[0] < conn.statements()[0][0]
    assert not any(t.upper().startswith("SET ") for _, t in conn.statements())
    assert len(conn.positions("commit")) == 1
    assert conn.positions("commit")[0] > conn.statements()[-1][0]


@pytest.mark.parametrize(
    ("error", "word"),
    [
        (psycopg.OperationalError("connection lost"), "indeterminate"),
        (psycopg.errors.SerializationFailure("conflict"), "rolled_back"),
    ],
)
def test_decide_commit_failure_prints_no_success(
    decide_env: None, capsys: pytest.CaptureFixture[str], error: Exception, word: str
) -> None:
    conn = FakeConn("pending", commit_error=error)
    code = run_decide(conn)
    captured = capsys.readouterr()
    assert code != 0
    assert captured.out == ""
    assert word in captured.err
    assert "approved" not in captured.err
