"""Unit tests for decision authority custody (H08). No database.

The SQL of ``hap.decide_request`` is checked as text here (the real behavior is for the
Núcleo's integration tests); the CLI and bootstrap run as real code against fakes.
"""

import re
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from hap.bootstrap import schema
from hap.decide.main import decide
from tests.unit.helpers import base_env, write_secrets
from tests.unit.test_bootstrap_unit import PASSWORDS, run_bootstrap
from tests.unit.test_bootstrap_unit import FakeConn as BootstrapConn
from tests.unit.test_persistence import RID, FakeConn, decision_doc

FUNCTION = "hap.decide_request(uuid, boolean)"


def norm(text: str) -> str:
    return " ".join(text.split())


# ---- the function --------------------------------------------------------------------------


def function_sql() -> str:
    text = norm(schema.CREATE_DECIDE_FUNCTION)
    assert text, "CREATE_DECIDE_FUNCTION is empty"
    return text


def test_function_signature_and_definer_with_fixed_search_path() -> None:
    text = function_sql()
    assert (
        "CREATE OR REPLACE FUNCTION hap.decide_request(p_request_id uuid, p_approve boolean)"
        in text
    )
    assert "SECURITY DEFINER" in text
    assert "SET search_path = pg_catalog, pg_temp" in text


def test_function_locks_checks_status_and_deadline_before_the_approval() -> None:
    text = function_sql()
    lock = text.index("FOR UPDATE")
    status = text.index("'pending'")
    deadline = text.index("clock_timestamp() >= r.expires_at")
    insert = text.index("INSERT INTO hap.approvals")
    assert lock < status < deadline < insert
    assert "NOW()" not in text.split("INSERT INTO hap.approvals")[0].upper().replace(
        "NOW()", "NOW()"
    )
    assert "'expired'" in text


def test_function_binds_the_approval_to_the_request_row() -> None:
    text = function_sql()
    assert "r.request_id, r.operation, r.target" in text


def test_function_is_in_the_bootstrap_order() -> None:
    names = [name for name, _ in schema.BOOTSTRAP_STATEMENTS]
    assert "CREATE_DECIDE_FUNCTION" in names
    assert names.index("CREATE_APPROVALS_TABLE") < names.index("CREATE_DECIDE_FUNCTION")
    assert names.index("CREATE_DECIDE_FUNCTION") < names.index("GRANT_PERMISSIONS")


# ---- grants ----------------------------------------------------------------------------------


def _without_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.startswith("--"))


def grants() -> str:
    return norm(schema.GRANT_PERMISSIONS)


def test_decider_may_only_execute_the_function() -> None:
    text = grants()
    assert f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO hap_decider" in text
    assert f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC" in text
    for statement in _without_comments(schema.GRANT_PERMISSIONS).split(";"):
        if "hap_decider" in statement:
            assert "ON FUNCTION" in statement or "ON SCHEMA" in statement, statement


def test_function_is_owned_by_the_non_login_owner() -> None:
    assert f"ALTER FUNCTION {FUNCTION} OWNER TO hap_decision_owner" in grants()
    assert "GRANT INSERT ON hap.approvals TO hap_decision_owner" in grants()


def test_executor_cannot_insert_approvals() -> None:
    text = grants()
    assert "REVOKE INSERT ON hap.approvals FROM hap_executor" in text
    assert "GRANT SELECT, UPDATE ON hap.approvals TO hap_executor" in text
    assert not re.search(r"GRANT [^;]*INSERT[^;]* ON hap\.approvals TO hap_executor", text)


def test_owner_role_is_a_plain_non_login_role() -> None:
    text = schema.owner_role_statement().as_string()
    assert "hap_decision_owner" in text
    assert "NOLOGIN" in text
    assert "PASSWORD" not in text.upper()
    assert "SUPERUSER" not in text.upper().replace("NOSUPERUSER", "")


def test_login_roles_include_the_decider() -> None:
    assert "hap_decider" in schema.LOGIN_ROLES


def test_bootstrap_reads_the_decider_file_and_creates_the_owner_first(tmp_path: Path) -> None:
    conn = BootstrapConn()
    code, _ = run_bootstrap(tmp_path, conn)
    assert code == 0
    texts = [e[1] for e in conn.events if e[0] == "execute"]
    owner = next(i for i, t in enumerate(texts) if "hap_decision_owner" in t and "NOLOGIN" in t)
    function = next(i for i, t in enumerate(texts) if "decide_request" in t and "CREATE" in t)
    assert owner < function
    assert any(
        e[0] == "execute"
        and e[2] == (schema.role_password_guc("hap_decider"), PASSWORDS["hap_decider"])
        for e in conn.events
    )


# ---- the CLI --------------------------------------------------------------------------------


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write_secrets(tmp_path, {"hap_decider": "pw"})
    for key, value in base_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    return tmp_path


def run_cli(conn: FakeConn, action: str = "approve") -> tuple[int, Any]:
    with patch.object(sys, "argv", ["hap.decide", action, str(RID)]):
        with patch("psycopg.connect", return_value=conn) as connect:
            return decide(), connect


def test_cli_connects_as_the_decider_and_calls_only_the_function(env: Path) -> None:
    conn = FakeConn("pending")
    code, connect = run_cli(conn)
    assert code == 0
    assert connect.call_args.kwargs["user"] == "hap_decider"
    assert connect.call_args.kwargs["password"] == "pw"
    statements = [text for _, text in conn.statements()]
    assert len(statements) == 1
    assert statements[0].startswith("SELECT hap.decide_request(")
    params = next(e[2] for e in conn.events if e[0] == "execute")
    assert params == (str(RID), True)
    for forbidden in ("hap.requests", "hap.approvals", "hap.resource", "INSERT", "UPDATE", "SET "):
        assert forbidden not in statements[0]


def test_cli_deny_passes_false(env: Path) -> None:
    conn = FakeConn("pending")
    conn.decision = decision_doc("denied")
    code, _ = run_cli(conn, "deny")
    params = next(e[2] for e in conn.events if e[0] == "execute")
    assert code == 0
    assert params == (str(RID), False)


def test_cli_relays_a_rejection_and_commits_it(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = FakeConn("pending")
    conn.decision = decision_doc("expired", "rejected", "expired")
    code, _ = run_cli(conn)
    captured = capsys.readouterr()
    assert code != 0
    assert captured.out == ""
    assert "expired" in captured.err
    assert len(conn.positions("commit")) == 1, "the expiry recorded by the function must commit"
    assert not conn.positions("rollback")


def test_cli_prints_the_recorded_state_after_commit(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    conn = FakeConn("pending")
    conn.decision = decision_doc("approved")
    code, _ = run_cli(conn)
    reply = json.loads(capsys.readouterr().out)
    assert code == 0
    assert reply["status"] == "approved"
    assert reply["request_id"] == str(RID)
    assert set(reply) >= {
        "request_id",
        "operation",
        "params",
        "status",
        "created_at",
        "expires_at",
        "result",
        "outcome",
    }
