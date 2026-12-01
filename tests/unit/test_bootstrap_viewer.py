"""N1: bootstrap creates hap_viewer when its secret file exists (option V). No database."""

import re
from pathlib import Path

import pytest

from hap.bootstrap.schema import (
    BOOTSTRAP_STATEMENTS,
    LOGIN_ROLES,
    VIEWER_GRANTS,
    VIEWER_ROLE,
    role_password_guc,
)
from tests.unit.helpers import NASTY
from tests.unit.test_bootstrap_unit import PASSWORDS, FakeConn, run_bootstrap

VIEWER_PASSWORD = "vie" + NASTY


def test_the_four_role_contract_of_e1_is_unchanged() -> None:
    assert VIEWER_ROLE == "hap_viewer"
    assert VIEWER_ROLE not in LOGIN_ROLES
    assert all("hap_viewer" not in statement for _, statement in BOOTSTRAP_STATEMENTS)


def test_viewer_grants_are_select_only_on_three_tables_and_nothing_else() -> None:
    text = " ".join(VIEWER_GRANTS)
    assert "GRANT USAGE ON SCHEMA hap TO hap_viewer" in text
    for table in ("hap.requests", "hap.resource", "hap.invocation_history"):
        assert re.search(rf"GRANT SELECT ON {re.escape(table)} TO hap_viewer", text), table
    upper = text.upper()
    for forbidden in (
        "INSERT",
        "UPDATE",
        "DELETE",
        "EXECUTE",
        "APPROVALS",
        "ORPHAN",
        "PUBLIC",
        "ALL",
        "FUNCTION",
        "SEQUENCE",
    ):
        assert forbidden not in upper, forbidden


def test_bootstrap_creates_the_viewer_when_its_secret_exists(tmp_path: Path) -> None:
    conn = FakeConn()
    code, _ = run_bootstrap(tmp_path, conn, files={**PASSWORDS, "hap_viewer": VIEWER_PASSWORD})
    assert code == 0
    executed = [e for e in conn.events if e[0] == "execute"]
    texts = [e[1] for e in executed]
    assert (
        "execute",
        "SELECT set_config(%s, %s, true)",
        (role_password_guc("hap_viewer"), VIEWER_PASSWORD),
    ) in conn.events
    setup = [i for i, t in enumerate(texts) if "DO " in t and "hap_viewer" in t]
    grants = [i for i, t in enumerate(texts) if "hap_viewer" in t and t.startswith("GRANT")]
    schema = [i for i, t in enumerate(texts) if "CREATE SCHEMA" in t]
    assert setup and grants and schema
    assert (
        max(setup) < min(schema) < min(grants)
    ), "the role exists before the schema and its grants come last"
    for text in texts:
        assert VIEWER_PASSWORD not in text
    kinds = [e[0] for e in conn.events]
    assert kinds.count("commit") == 1 and "rollback" not in kinds


def test_bootstrap_without_the_viewer_secret_is_the_e1_bootstrap_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    conn = FakeConn()
    code, _ = run_bootstrap(tmp_path, conn)
    out = capsys.readouterr().out
    assert code == 0
    assert not any("hap_viewer" in str(e) for e in conn.events)
    assert "hap_viewer" in out and "not created" in out
