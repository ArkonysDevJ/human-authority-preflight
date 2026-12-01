"""Helpers shared by integration tests. Preparation and observation paths live here.

Nothing in this module imports the code under test. Secrets are read with plain file I/O.
"""

import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def read_secret(directory: Path, name: str) -> str:
    """Read a role-named file; remove one trailing newline only."""
    text = (directory / name).read_bytes().decode("utf-8")
    return text[:-1] if text.endswith("\n") else text


def connect_as(
    host: str, port: int, dbname: str, role: str, secret_dir: Path
) -> psycopg.Connection[Any]:
    """Open a new connection as ``role`` using keyword arguments."""
    return psycopg.connect(
        host=host, port=port, dbname=dbname, user=role, password=read_secret(secret_dir, role)
    )


def run_module(
    module: str,
    secret_dir: Path,
    host: str,
    port: str,
    dbname: str,
    extra: dict[str, str] | None = None,
    args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``python -m <module>`` as a separate process and wait for it to exit."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HAP_DB_HOST": host,
        "HAP_DB_PORT": port,
        "HAP_DB_NAME": dbname,
        "HAP_SECRET_DIR": str(secret_dir),
    }
    env.update(extra or {})
    return subprocess.run(
        [sys.executable, "-m", module, *(args or [])],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


async def list_mcp_tools(secret_dir: Path, host: str, port: str, dbname: str) -> list[str]:
    """Start ``python -m hap.mcp_server`` over stdio, initialize, and return tool names."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hap.mcp_server"],
        env={
            "PATH": os.environ.get("PATH", ""),
            "HAP_DB_HOST": host,
            "HAP_DB_PORT": port,
            "HAP_DB_NAME": dbname,
            "HAP_SECRET_DIR": str(secret_dir),
        },
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
            return [tool.name for tool in result.tools]


@asynccontextmanager
async def mcp_session(
    secret_dir: Path,
    host: str,
    port: str,
    dbname: str,
    extra_env: dict[str, str] | None = None,
) -> AsyncIterator[ClientSession]:
    """Start ``python -m hap.mcp_server`` over stdio and yield an initialized client.

    Leaving the context closes the client and ends the server process.
    """
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hap.mcp_server"],
        env={
            "PATH": os.environ.get("PATH", ""),
            "HAP_DB_HOST": host,
            "HAP_DB_PORT": port,
            "HAP_DB_NAME": dbname,
            "HAP_SECRET_DIR": str(secret_dir),
            **(extra_env or {}),
        },
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def call_tool(session: ClientSession, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Call a tool and parse its single JSON text reply."""
    result = await session.call_tool(name, arguments)
    text = result.content[0].text  # type: ignore[union-attr]
    parsed = json.loads(text)
    assert isinstance(parsed, dict)
    return parsed


EXPECTED_PRIVILEGES: dict[str, dict[str, set[str]]] = {
    "hap_executor": {
        "requests": {"SELECT", "INSERT", "UPDATE"},
        "approvals": {"SELECT", "UPDATE"},
        "resource": {"SELECT", "UPDATE"},
        "invocation_history": {"SELECT", "INSERT"},
        "orphan_invocations": {"SELECT", "INSERT", "DELETE"},
    },
    "hap_agent": {
        "requests": {"SELECT"},
        "approvals": set(),
        "resource": set(),
        "invocation_history": {"SELECT"},
        "orphan_invocations": {"SELECT"},
    },
    "hap_decider": {
        "requests": set(),
        "approvals": set(),
        "resource": set(),
        "invocation_history": set(),
        "orphan_invocations": set(),
    },
    "hap_viewer": {
        "requests": {"SELECT"},
        "approvals": set(),
        "resource": {"SELECT"},
        "invocation_history": {"SELECT"},
        "orphan_invocations": set(),
    },
    "hap_observer": {
        "requests": set(),
        "approvals": set(),
        "resource": {"SELECT"},
        "invocation_history": {"SELECT"},
        "orphan_invocations": {"SELECT"},
    },
}


def assert_roles_and_privileges(conn: psycopg.Connection[Any]) -> None:
    """Check login attributes and effective table privileges from ``conn``."""
    cur = conn.cursor()
    for role, tables in EXPECTED_PRIVILEGES.items():
        cur.execute(
            "SELECT rolcanlogin, rolsuper, rolcreaterole, rolcreatedb "
            "FROM pg_roles WHERE rolname = %s",
            (role,),
        )
        assert cur.fetchone() == (True, False, False, False), role
        for table, expected in tables.items():
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                cur.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    (role, f"hap.{table}", privilege),
                )
                row = cur.fetchone()
                assert row is not None
                assert row[0] == (privilege in expected), (role, table, privilege)
