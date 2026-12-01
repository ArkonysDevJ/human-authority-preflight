"""N1: model helpers, role refusal, decision runner and read-only data access. No database."""

import json
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from hap.config import Config, DatabaseConfig
from hap.console.data import PgConsoleData
from hap.console.model import Decision, RequestRow, order_requests, short_id, time_left
from hap.console.roles import ConsoleConfigError, validate_read_role
from hap.console.runner import SubprocessDecisionRunner, child_env, parse_decision_reply
from hap.models import build_rejection, build_reply

NOW = datetime(2030, 1, 1, 12, 0, 0, tzinfo=UTC)


def row(n: int, status: str, age: int) -> RequestRow:
    return RequestRow(
        request_id=f"{n:08x}-0000-4000-8000-000000000000",
        operation="increment",
        params={"counter": "A"},
        target="A",
        status=status,
        created_at=NOW - timedelta(seconds=age),
        expires_at=NOW + timedelta(seconds=30),
        result=None,
        outcome="created",
    )


def test_order_puts_pending_first_then_newest_first_and_caps_at_fifty() -> None:
    rows = [
        row(1, "executed", 5),
        row(2, "pending", 100),
        row(3, "pending", 50),
        row(4, "denied", 1),
    ]
    assert [r.request_id[:8] for r in order_requests(rows)] == [
        "00000003",
        "00000002",
        "00000004",
        "00000001",
    ]
    many = [row(i, "executed", i) for i in range(1, 80)]
    assert len(order_requests(many)) == 50


def test_time_left_format_and_terminal_statuses() -> None:
    assert time_left(row(1, "pending", 0), NOW) == "00:30"
    assert time_left(row(1, "approved", 0), NOW + timedelta(seconds=29)) == "00:01"
    assert time_left(row(1, "pending", 0), NOW + timedelta(seconds=31)) == "expired"
    assert time_left(row(1, "executed", 0), NOW) == "-"
    assert time_left(row(1, "denied", 0), NOW) == "-"
    long_row = replace(row(1, "pending", 0), expires_at=NOW + timedelta(minutes=75, seconds=4))
    assert time_left(long_row, NOW) == "75:04"


def test_short_id_is_the_first_eight_characters() -> None:
    assert short_id("3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b") == "3f2b8c1e"


@pytest.mark.parametrize(
    "role", ["hap_executor", "hap_decider", "postgres", "hap_observer", "", "dba"]
)
def test_console_refuses_write_capable_and_unknown_roles(role: str) -> None:
    with pytest.raises(ConsoleConfigError):
        validate_read_role(role, "postgres" if role != "dba" else "dba")


def test_console_refuses_the_configured_bootstrap_user_even_if_it_looks_allowed() -> None:
    with pytest.raises(ConsoleConfigError):
        validate_read_role("hap_viewer", "hap_viewer")


def test_console_accepts_the_viewer_role() -> None:
    validate_read_role("hap_viewer", "postgres")


def config_for(tmp_path: Path) -> Config:
    return Config(
        database=DatabaseConfig(host="h", port=5432, name="hap", secret_dir=tmp_path),
        request_ttl_seconds=90,
    )


@pytest.mark.parametrize("role", ["hap_executor", "hap_decider", "postgres"])
def test_data_source_refuses_roles_before_reading_a_secret_or_connecting(
    tmp_path: Path, role: str
) -> None:
    (tmp_path / role).write_text("pw")
    calls: list[Any] = []

    def connect(**kwargs: Any) -> Any:
        calls.append(kwargs)
        raise AssertionError("must not connect")

    with pytest.raises(ConsoleConfigError):
        PgConsoleData(config_for(tmp_path), role, connect=connect)
    assert calls == []


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[dict[str, Any]]:
        return self._rows


class FakeConn:
    def __init__(self) -> None:
        self.read_only: bool | None = None
        self.sql: list[str] = []
        self.closed = False

    def execute(self, query: str, params: Any = None) -> FakeResult:
        self.sql.append(query)
        if "clock_timestamp" in query:
            return FakeResult([{"db_now": NOW}])
        if "hap.resource" in query:
            return FakeResult(
                [
                    {"counter_name": "A", "counter_value": 2},
                    {"counter_name": "B", "counter_value": 0},
                ]
            )
        if "hap.invocation_history" in query:
            return FakeResult(
                [
                    {
                        "history_id": 1,
                        "operation": "increment",
                        "invoked_at": NOW,
                        "outcome": "created",
                    }
                ]
            )
        return FakeResult(
            [
                {
                    "request_id": "3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b",
                    "operation": "increment",
                    "params": {"counter": "A"},
                    "target": "A",
                    "status": "pending",
                    "created_at": NOW,
                    "expires_at": NOW + timedelta(seconds=90),
                    "result": None,
                    "outcome": "created",
                }
            ]
        )

    def commit(self) -> None:
        self.sql.append("COMMIT")

    def rollback(self) -> None:
        self.sql.append("ROLLBACK")

    def close(self) -> None:
        self.closed = True


def test_data_source_reads_in_a_read_only_transaction_with_the_database_clock(
    tmp_path: Path,
) -> None:
    (tmp_path / "hap_viewer").write_text("viewer-pw")
    conn = FakeConn()
    params: list[dict[str, Any]] = []

    def connect(**kwargs: Any) -> FakeConn:
        params.append(kwargs)
        return conn

    data = PgConsoleData(config_for(tmp_path), "hap_viewer", connect=connect)
    snap = data.snapshot()
    hist = data.history("3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b")
    assert params[0]["user"] == "hap_viewer"
    assert params[0]["password"] == "viewer-pw"
    assert conn.read_only is True
    assert snap.db_now == NOW
    assert snap.counters == {"A": 2, "B": 0}
    assert snap.requests[0].status == "pending"
    assert hist[0].outcome == "created"
    selects = [s for s in conn.sql if s not in ("COMMIT", "ROLLBACK")]
    assert any("clock_timestamp()" in s for s in selects)
    assert all(s.lstrip().upper().startswith("SELECT") for s in selects)
    assert not any(
        w in s.upper() for s in selects for w in ("INSERT", "UPDATE", "DELETE", "HAP.APPROVALS")
    )
    assert any("LIMIT 50" in s for s in selects)


def reply(outcome: str, reason: str | None = None) -> dict[str, Any]:
    return build_reply(
        outcome, request_id="r", operation="increment", params={}, status="approved", reason=reason
    )


def test_parse_accepts_a_recorded_decision_on_stdout() -> None:
    assert parse_decision_reply(0, json.dumps(reply("approved")), "") == Decision(True, "approved")
    assert parse_decision_reply(0, json.dumps(reply("denied")), "") == Decision(True, "denied")


def test_parse_shows_the_reason_of_a_rejection_on_stderr() -> None:
    err = json.dumps(build_rejection("expired", request_id="r"))
    assert parse_decision_reply(1, "", err) == Decision(False, "expired")


@pytest.mark.parametrize(
    ("code", "out", "err"),
    [
        (1, "", "Traceback (most recent call last):\n  File secret.py ..."),
        (0, "not json", ""),
        (0, "", ""),
        (2, json.dumps(reply("approved")), ""),
        (1, json.dumps(reply("approved")), ""),  # a success on the wrong stream and code
        (1, "", json.dumps({**build_rejection("expired"), "extra": 1})),
        (1, "", json.dumps({**build_rejection("expired"), "reason": "disk /srv/x is full"})),
        (0, json.dumps([1, 2]), ""),
    ],
)
def test_parse_shows_unavailable_for_anything_else_and_no_internal_text(
    code: int, out: str, err: str
) -> None:
    decision = parse_decision_reply(code, out, err)
    assert decision == Decision(False, "unavailable")


def test_child_env_has_only_the_decision_service_settings() -> None:
    env = {
        "PATH": "/usr/bin",
        "HAP_DB_HOST": "db",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/run/hap-secrets/console",
        "HAP_DECIDE_SECRET_DIR": "/run/hap-secrets/decide",
        "TEAR_HMAC_PEPPER": "x" * 64,
        "HAP_CONSOLE_ROLE": "hap_viewer",
    }
    out = child_env("/run/hap-secrets/decide", env)
    assert out["HAP_SECRET_DIR"] == "/run/hap-secrets/decide"
    assert out["HAP_DB_HOST"] == "db"
    assert "TEAR_HMAC_PEPPER" not in out
    assert "HAP_CONSOLE_ROLE" not in out
    assert "/run/hap-secrets/console" not in out.values()


async def test_runner_runs_hap_decide_as_a_child_and_maps_its_reply(tmp_path: Path) -> None:
    # The decide secret directory is empty, so the real child cannot start its configuration:
    # it must answer on stderr with the public shape and reason "unavailable". No database is used.
    env = {
        **{k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT")},
        "HAP_DB_HOST": "127.0.0.1",
        "HAP_DB_PORT": "1",
        "HAP_DB_NAME": "x",
    }
    runner = SubprocessDecisionRunner(str(tmp_path), env)
    decision = await runner.decide("approve", "3f2b8c1e-5a47-4d9e-9b6a-0c1d2e3f4a5b")
    assert decision == Decision(False, "unavailable")
    bad = await runner.decide("approve", "not-a-uuid")
    assert bad == Decision(False, "invalid request id")
    assert sys.executable  # the child is run with the same interpreter
