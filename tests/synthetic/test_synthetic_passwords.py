"""Synthetic-password integration test (E1-P1). Runs against a fresh cluster ``db_synth``.

Secrets are generated at run time by ``scripts/make_synthetic_secrets.py``; none are committed.
"""

import os
from pathlib import Path

import pytest

from tests.support import (
    assert_roles_and_privileges,
    connect_as,
    list_mcp_tools,
    run_module,
)

BASE = Path(os.environ.get("HAP_SYNTH_SECRETS", "/run/hap-synth"))
HOST = os.environ.get("HAP_SYNTH_DB_HOST", "")
PORT = os.environ.get("HAP_SYNTH_DB_PORT", "5432")
NAME = os.environ.get("HAP_SYNTH_DB_NAME", "hap")

pytestmark = pytest.mark.skipif(not HOST, reason="HAP_SYNTH_DB_HOST is not set")


def observer_counters() -> dict[str, int]:
    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        rows = conn.execute("SELECT counter_name, counter_value FROM hap.resource").fetchall()
    return dict(rows)


def test_synthetic_passwords_work_end_to_end() -> None:
    first = run_module("hap.bootstrap", BASE / "bootstrap", HOST, PORT, NAME)
    assert first.returncode == 0, first.stderr
    assert observer_counters() == {"A": 0, "B": 0}

    with connect_as(HOST, int(PORT), NAME, "hap_observer", BASE / "observe") as conn:
        assert_roles_and_privileges(conn)

    with connect_as(HOST, int(PORT), NAME, "hap_viewer", BASE / "console") as conn:
        assert conn.execute("SELECT count(*) FROM hap.resource").fetchone() == (2,)

    second = run_module("hap.bootstrap", BASE / "bootstrap", HOST, PORT, NAME)
    assert second.returncode == 0, second.stderr

    observed = run_module("hap.observe", BASE / "observe", HOST, PORT, NAME)
    assert observed.returncode == 0, observed.stderr

    with connect_as(HOST, int(PORT), NAME, "hap_executor", BASE / "mcp") as conn:
        assert conn.execute("SELECT 1").fetchone() == (1,)


async def test_synthetic_mcp_lists_three_tools() -> None:
    names = await list_mcp_tools(BASE / "mcp", HOST, PORT, NAME)
    assert sorted(names) == ["execute_request", "get_request", "request_operation"]
