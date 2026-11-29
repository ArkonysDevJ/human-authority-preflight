"""Unit tests for bootstrap composition and behavior (H01, H02). No database."""

import logging
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
import pytest
from psycopg import sql

from hap.bootstrap.main import bootstrap
from hap.bootstrap.schema import BOOTSTRAP_STATEMENTS, role_password_guc, role_setup_statement
from tests.unit.helpers import NASTY, base_env, write_secrets

ROLES = ["hap_executor", "hap_agent", "hap_observer", "hap_decider"]
PASSWORDS = {
    "postgres": "adm" + NASTY,
    "hap_executor": "exe" + NASTY,
    "hap_agent": "age" + NASTY,
    "hap_observer": "obs" + NASTY,
    "hap_decider": "dec" + NASTY,
}


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self.conn = conn

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, query: Any, params: Any = None) -> None:
        text = query.as_string() if isinstance(query, sql.Composable) else str(query)
        self.conn.events.append(("execute", text, params))
        if self.conn.fail_at is not None and len(self.conn.executed) == self.conn.fail_at:
            self.conn.executed.append(text)
            raise psycopg.errors.InsufficientPrivilege(f"denied for password {NASTY}")
        self.conn.executed.append(text)


class FakeConn:
    def __init__(self, fail_at: int | None = None) -> None:
        self.events: list[tuple[Any, ...]] = []
        self.executed: list[str] = []
        self.fail_at = fail_at

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        self.events.append(("commit",))

    def rollback(self) -> None:
        self.events.append(("rollback",))

    def close(self) -> None:
        self.events.append(("close",))


def run_bootstrap(
    tmp_path: Path, conn: FakeConn, extra_env: dict[str, str] | None = None, files: Any = None
) -> tuple[int, Any]:
    write_secrets(tmp_path, PASSWORDS if files is None else files)
    env = base_env(tmp_path) | (extra_env or {})
    with patch.dict(os.environ, env, clear=True):
        with patch("psycopg.connect", return_value=conn) as connect:
            code = bootstrap()
    return code, connect


def test_role_statement_has_no_password_and_no_placeholder() -> None:
    for role in ROLES:
        text = role_setup_statement(role).as_string()
        assert role in text
        assert role_password_guc(role) in text
        assert "%(" not in text
        assert "%s" not in text
        for password in PASSWORDS.values():
            assert password not in text


def test_guc_names_are_distinct_valid_custom_settings() -> None:
    names = [role_password_guc(r) for r in ROLES]
    assert len(set(names)) == len(ROLES)
    for name in names:
        assert name.count(".") == 1


def test_schema_statements_are_composed_with_psycopg_sql() -> None:
    from hap.bootstrap.main import all_schema_statements

    statements = all_schema_statements()
    assert len(statements) == len(BOOTSTRAP_STATEMENTS)
    assert all(isinstance(s, sql.Composable) for s in statements)


def test_bootstrap_connects_with_keywords_as_admin(tmp_path: Path) -> None:
    code, connect = run_bootstrap(tmp_path, FakeConn())
    assert code == 0
    assert connect.call_args.args == ()
    assert connect.call_args.kwargs["user"] == "postgres"
    assert connect.call_args.kwargs["password"] == PASSWORDS["postgres"]
    assert connect.call_args.kwargs["dbname"] == "hapdb"
    assert not connect.call_args.kwargs.get("autocommit", False)


def test_bootstrap_user_is_configurable(tmp_path: Path) -> None:
    files = dict(PASSWORDS)
    files["dba"] = files.pop("postgres")
    code, connect = run_bootstrap(tmp_path, FakeConn(), {"HAP_BOOTSTRAP_USER": "dba"}, files)
    assert code == 0
    assert connect.call_args.kwargs["user"] == "dba"
    assert connect.call_args.kwargs["password"] == PASSWORDS["postgres"]


def test_bootstrap_needs_only_its_four_files(tmp_path: Path) -> None:
    code, _ = run_bootstrap(tmp_path, FakeConn())
    assert code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(PASSWORDS)


def test_passwords_travel_only_as_bound_parameters(tmp_path: Path) -> None:
    conn = FakeConn()
    code, _ = run_bootstrap(tmp_path, conn)
    assert code == 0
    for role in ROLES:
        expected = (role_password_guc(role), PASSWORDS[role])
        assert ("execute", "SELECT set_config(%s, %s, true)", expected) in conn.events
    for _kind, text, params in (e for e in conn.events if e[0] == "execute"):
        for password in PASSWORDS.values():
            assert password not in text
        if "DO " in text:
            assert params is None


def test_everything_runs_in_one_transaction(tmp_path: Path) -> None:
    conn = FakeConn()
    code, _ = run_bootstrap(tmp_path, conn)
    kinds = [e[0] for e in conn.events]
    assert code == 0
    assert kinds.count("commit") == 1
    assert "rollback" not in kinds
    assert kinds.index("commit") == max(i for i, k in enumerate(kinds) if k == "execute") + 1
    assert any(e[0] == "execute" and "hap.resource" in e[1] for e in conn.events)


def test_failure_rolls_back_and_leaks_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    conn = FakeConn(fail_at=5)
    code, _ = run_bootstrap(tmp_path, conn)
    captured = capsys.readouterr()
    kinds = [e[0] for e in conn.events]
    assert code != 0
    assert "rollback" in kinds
    assert "commit" not in kinds
    everything = captured.out + captured.err + caplog.text
    for password in PASSWORDS.values():
        assert password not in everything


def test_missing_role_file_names_it_and_does_not_connect(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = {k: v for k, v in PASSWORDS.items() if k != "hap_agent"}
    code, connect = run_bootstrap(tmp_path, FakeConn(), files=files)
    err = capsys.readouterr().err
    assert code != 0
    assert "hap_agent" in err
    assert connect.call_count == 0
    for password in PASSWORDS.values():
        assert password not in err


def test_missing_admin_file_names_it(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    files = {k: v for k, v in PASSWORDS.items() if k != "postgres"}
    code, connect = run_bootstrap(tmp_path, FakeConn(), files=files)
    assert code != 0
    assert "postgres" in capsys.readouterr().err
    assert connect.call_count == 0


def test_connect_failure_does_not_leak_password(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_secrets(tmp_path, PASSWORDS)
    leaking = psycopg.OperationalError(f"auth failed {PASSWORDS['postgres']}")
    with patch.dict(os.environ, base_env(tmp_path), clear=True):
        with patch("psycopg.connect", side_effect=leaking):
            code = bootstrap()
    captured = capsys.readouterr()
    assert code != 0
    assert PASSWORDS["postgres"] not in captured.out + captured.err


@pytest.mark.parametrize("missing", ["HAP_DB_HOST", "HAP_DB_PORT", "HAP_DB_NAME"])
def test_missing_db_variable_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], missing: str
) -> None:
    write_secrets(tmp_path, PASSWORDS)
    env = base_env(tmp_path)
    del env[missing]
    with patch.dict(os.environ, env, clear=True):
        assert bootstrap() != 0
    assert missing in capsys.readouterr().err
