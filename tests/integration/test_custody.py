"""Integration tests for decision authority custody (H08). The Núcleo runs them in Compose.

Role checks are actual attempts by the restricted role, observed to fail with a privilege
error. Observations use new connections opened after the producing process has exited.
"""

import uuid
from datetime import timedelta

import pytest
from psycopg import errors

from tests.integration.public import (
    BASE,
    HOST,
    NAME,
    PORT,
    counters,
    create,
    db_connection,
    db_now,
    decide,
    decide_raw,
    execute,
    positive_control,
    stored,
    wait_db_until,
)
from tests.support import connect_as

TABLES = {
    "resource": "counter_value",
    "requests": "status",
    "approvals": "consumed",
    "invocation_history": "outcome",
    "orphan_invocations": "outcome",
}
SECRETS = {
    "hap_decider": BASE / "decide",
    "hap_executor": BASE / "mcp",
    "hap_agent": BASE / "tests",
    "hap_observer": BASE / "observe",
}


def attempt(role: str, statement: str, params: tuple[object, ...] = ()) -> None:
    """Run one statement as ``role`` on a new connection and always roll back."""
    with connect_as(HOST, int(PORT), NAME, role, SECRETS[role]) as conn:
        try:
            conn.execute(statement, params)  # type: ignore[arg-type]
        finally:
            conn.rollback()


def statements(table: str, column: str) -> dict[str, str]:
    return {
        "SELECT": f"SELECT 1 FROM hap.{table} LIMIT 1",
        "INSERT": f"INSERT INTO hap.{table} DEFAULT VALUES",
        "UPDATE": f"UPDATE hap.{table} SET {column} = {column} WHERE false",
        "DELETE": f"DELETE FROM hap.{table} WHERE false",
    }


@pytest.mark.parametrize("table", list(TABLES))
@pytest.mark.parametrize("action", ["SELECT", "INSERT", "UPDATE", "DELETE"])
def test_decider_has_no_privilege_on_any_table(table: str, action: str) -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        attempt("hap_decider", statements(table, TABLES[table])[action])


async def test_decider_can_call_the_function_on_a_pending_request() -> None:
    request_id = await create("A")
    with connect_as(HOST, int(PORT), NAME, "hap_decider", BASE / "decide") as conn:
        row = conn.execute("SELECT hap.decide_request(%s, true)", (request_id,)).fetchone()
        conn.commit()
    assert row is not None
    assert row[0]["decision"] == "recorded"
    assert stored(request_id)["status"] == "approved"


def test_executor_cannot_create_approvals() -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        attempt(
            "hap_executor",
            "INSERT INTO hap.approvals (request_id, operation, target, approved) "
            "VALUES (%s, 'increment', 'A', true)",
            (str(uuid.uuid4()),),
        )


def test_executor_keeps_the_powers_it_needs() -> None:
    attempt("hap_executor", "UPDATE hap.resource SET counter_value = counter_value WHERE false")
    attempt("hap_executor", "UPDATE hap.approvals SET consumed = consumed WHERE false")
    attempt("hap_executor", "SELECT 1 FROM hap.approvals LIMIT 1")


@pytest.mark.parametrize("role", ["hap_agent", "hap_observer", "hap_decider"])
@pytest.mark.parametrize("action", ["INSERT", "UPDATE", "DELETE"])
def test_c11_only_the_executor_can_write_the_resource(role: str, action: str) -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        attempt(role, statements("resource", "counter_value")[action])


def test_c11_executor_is_the_only_non_superuser_login_with_resource_write() -> None:
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        logins = [
            r[0]
            for r in conn.execute(
                "SELECT rolname FROM pg_roles WHERE rolcanlogin AND NOT rolsuper"
            ).fetchall()
        ]
        writers = []
        for role in logins:
            for privilege in ("INSERT", "UPDATE", "DELETE"):
                row = conn.execute(
                    "SELECT has_table_privilege(%s, 'hap.resource', %s)", (role, privilege)
                ).fetchone()
                if row is not None and row[0]:
                    writers.append(role)
        conn.rollback()
    assert set(writers) == {"hap_executor"}


async def test_decision_flow_over_the_public_interfaces() -> None:
    before = counters()
    request_id = await create("A")
    decide("approve", request_id)
    assert stored(request_id)["status"] == "approved"
    reply = await execute(request_id)
    assert reply["status"] == "executed", reply
    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]


async def test_c06_through_the_function_leaves_no_usable_approval() -> None:
    before = counters()
    request_id = await create("B", ttl=3)
    monitor = db_connection()
    try:
        await wait_db_until(monitor, stored(request_id)["expires_at"] + timedelta(seconds=1))
        assert db_now(monitor) >= stored(request_id)["expires_at"]
    finally:
        monitor.close()
    done = decide_raw("approve", request_id)
    assert done.returncode != 0, done.stdout
    assert stored(request_id)["status"] == "expired"
    with connect_as(HOST, int(PORT), NAME, "hap_executor", BASE / "mcp") as conn:
        row = conn.execute(
            "SELECT count(*) FROM hap.approvals WHERE request_id = %s", (request_id,)
        ).fetchone()
        conn.rollback()
    assert row is not None and row[0] == 0
    reply = await execute(request_id)
    assert reply["outcome"] == "rejected", reply
    assert counters() == before
    await positive_control("B")
