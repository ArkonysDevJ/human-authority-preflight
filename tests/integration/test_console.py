"""N2: the console against the real database, through public entry points only.

Written by the builder, run by the Núcleo (Docker Compose). The console reads as ``hap_viewer``
(option V) and decides through the child process ``python -m hap.decide``. Observers open new
connections after the producing processes exited: ``hap_agent`` for the request row,
``hap_observer`` for the counters. Waits use the database clock.
"""

import os
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hap.config import Config, DatabaseConfig
from hap.console.app import ConsoleApp
from hap.console.data import PgConsoleData
from hap.console.runner import SubprocessDecisionRunner
from tests.integration.public import (
    BASE,
    HOST,
    MARGIN,
    NAME,
    PORT,
    counters,
    create,
    db_connection,
    execute,
    stored,
    wait_db_until,
)
from tests.support import connect_as

VIEWER = "hap_viewer"


def make_app() -> ConsoleApp:
    config = Config(
        database=DatabaseConfig(host=HOST, port=int(PORT), name=NAME, secret_dir=BASE / "console"),
        request_ttl_seconds=90,
    )
    runner = SubprocessDecisionRunner(
        str(BASE / "decide"),
        {
            "PATH": os.environ.get("PATH", ""),
            "HAP_DB_HOST": HOST,
            "HAP_DB_PORT": PORT,
            "HAP_DB_NAME": NAME,
        },
    )
    return ConsoleApp(PgConsoleData(config, VIEWER), runner, refresh_interval=3600.0)


async def decide_in_console(request_id: str, key: str) -> ConsoleApp:
    """Select ``request_id`` in the console, press ``key`` (a or d) and confirm with y."""
    app = make_app()
    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.pause()
        for _ in range(60):
            if app.selected_request_id == request_id:
                break
            await pilot.press("down")
            await pilot.pause()
        assert app.selected_request_id == request_id, "the request is not in the console table"
        await pilot.press(key)
        await pilot.press("y")
        await pilot.pause()
    return app


async def test_console_approves_and_exactly_one_unit_follows() -> None:
    before = counters()
    request_id = await create("A")
    app = await decide_in_console(request_id, "a")
    assert "approved" in app.status_text
    assert stored(request_id)["status"] == "approved"  # a new hap_agent connection
    reply = await execute(request_id)
    assert reply["status"] == "executed", reply
    after = counters()
    assert after["A"] == before["A"] + 1
    assert after["B"] == before["B"]


async def test_console_denies_and_nothing_executes() -> None:
    before = counters()
    request_id = await create("B")
    app = await decide_in_console(request_id, "d")
    assert "denied" in app.status_text
    assert stored(request_id)["status"] == "denied"
    reply = await execute(request_id)
    assert reply["status"] == "denied", reply
    assert counters() == before


async def test_console_does_not_approve_an_expired_request() -> None:
    before = counters()
    request_id = await create("A", ttl=2)
    row = stored(request_id)
    with db_connection() as conn:
        await wait_db_until(conn, row["expires_at"] + MARGIN - timedelta(seconds=1))
    app = await decide_in_console(request_id, "a")
    assert "expired" in app.status_text
    assert stored(request_id)["status"] == "expired"
    reply = await execute(request_id)
    assert reply["status"] == "expired", reply
    assert counters() == before


def viewer() -> psycopg.Connection[Any]:
    return connect_as(HOST, int(PORT), NAME, VIEWER, BASE / "console")


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO hap.requests (operation, params, target, status, expires_at, outcome) "
        "VALUES ('increment', '{}', 'A', 'pending', now(), 'created')",
        "UPDATE hap.requests SET status = 'approved'",
        "DELETE FROM hap.requests",
        "UPDATE hap.resource SET counter_value = counter_value + 1",
        "INSERT INTO hap.invocation_history (request_id, operation, outcome) "
        "VALUES (gen_random_uuid(), 'increment', 'read')",
        "INSERT INTO hap.approvals (request_id, operation, target, approved) "
        "VALUES (gen_random_uuid(), 'increment', 'A', true)",
        "DELETE FROM hap.orphan_invocations",
    ],
)
def test_viewer_cannot_write(statement: str) -> None:
    with viewer() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


@pytest.mark.parametrize("table", ["hap.approvals", "hap.orphan_invocations"])
def test_viewer_cannot_read_approvals_or_orphans(table: str) -> None:
    with viewer() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(f"SELECT * FROM {table}")  # noqa: S608 (fixed names)


def test_viewer_cannot_execute_the_decision_function() -> None:
    with viewer() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT hap.decide_request(gen_random_uuid(), true)")


def test_viewer_can_read_the_three_tables() -> None:
    with viewer() as conn:
        for table in ("hap.requests", "hap.resource", "hap.invocation_history"):
            conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
