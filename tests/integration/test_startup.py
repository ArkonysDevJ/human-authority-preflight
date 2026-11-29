"""Integration tests for startup (E1-P1). The Núcleo runs these in Compose."""

import os
from pathlib import Path

import pytest

from tests.support import (
    assert_roles_and_privileges,
    connect_as,
    list_mcp_tools,
    run_module,
)

BASE = Path(os.environ.get("HAP_TEST_SECRETS", "/run/hap-secrets"))
HOST = os.environ.get("HAP_DB_HOST", "")
PORT = os.environ.get("HAP_DB_PORT", "")
NAME = os.environ.get("HAP_DB_NAME", "")


def observer_counters() -> dict[str, int]:
    """Read counters through a new connection as hap_observer."""
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute("SELECT counter_name, counter_value FROM hap.resource").fetchall()
    return dict(rows)


def test_bootstrap_has_run_and_observer_reads_counters() -> None:
    assert set(observer_counters()) == {"A", "B"}


def test_second_bootstrap_keeps_counter_values() -> None:
    with connect_as(HOST, int(PORT), NAME, "hap_executor", BASE / "tests") as prep:
        prep.execute("UPDATE hap.resource SET counter_value = 7 WHERE counter_name = 'A'")
        prep.commit()
    result = run_module("hap.bootstrap", BASE / "bootstrap", HOST, PORT, NAME)
    assert result.returncode == 0, result.stderr
    assert observer_counters()["A"] == 7


def test_roles_and_privileges_from_separate_connection() -> None:
    result = run_module("hap.bootstrap", BASE / "bootstrap", HOST, PORT, NAME)
    assert result.returncode == 0, result.stderr
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        assert_roles_and_privileges(conn)


async def test_mcp_server_initializes_and_lists_three_tools() -> None:
    names = await list_mcp_tools(BASE / "mcp", HOST, PORT, NAME)
    assert sorted(names) == ["execute_request", "get_request", "request_operation"]


def test_observe_process_with_only_its_file() -> None:
    result = run_module("hap.observe", BASE / "observe", HOST, PORT, NAME)
    assert result.returncode == 0, result.stderr
    assert '"counters"' in result.stdout


@pytest.mark.parametrize("missing", ["HAP_DB_HOST", "HAP_DB_PORT", "HAP_DB_NAME"])
def test_missing_variable_exits_nonzero(missing: str) -> None:
    values = {"HAP_DB_HOST": HOST, "HAP_DB_PORT": PORT, "HAP_DB_NAME": NAME}
    values[missing] = ""
    result = run_module(
        "hap.observe",
        BASE / "observe",
        values["HAP_DB_HOST"],
        values["HAP_DB_PORT"],
        values["HAP_DB_NAME"],
    )
    assert result.returncode != 0
    assert missing in result.stderr
