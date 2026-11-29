"""
Pytest fixtures for integration tests.

Preparation connections are opened with plain keyword arguments and plain file reads,
never through the code under test.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from hap.config import Config, DatabaseConfig
from tests.support import read_secret


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is required for integration tests")
    return value


@pytest.fixture(scope="session")
def config() -> Config:
    """Build the HAP configuration from the required environment variables."""
    db_config = DatabaseConfig(
        host=_required("HAP_DB_HOST"),
        port=int(_required("HAP_DB_PORT")),
        name=_required("HAP_DB_NAME"),
        secret_dir=Path(_required("HAP_SECRET_DIR")),
    )
    return Config(
        database=db_config, request_ttl_seconds=int(os.getenv("HAP_REQUEST_TTL_SECONDS", "90"))
    )


def _connect(config: Config, role: str) -> psycopg.Connection:
    return psycopg.connect(
        host=config.database.host,
        port=config.database.port,
        dbname=config.database.name,
        user=role,
        password=read_secret(config.database.secret_dir, role),
        autocommit=False,
    )


@pytest.fixture
def executor_conn(config: Config) -> Iterator[psycopg.Connection]:
    """Preparation connection as hap_executor."""
    conn = _connect(config, "hap_executor")
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def agent_conn(config: Config) -> Iterator[psycopg.Connection]:
    """Connection as hap_agent."""
    conn = _connect(config, "hap_agent")
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def reset_counters(executor_conn: psycopg.Connection) -> None:
    """Reset counters to 0 before each test (declared preparation path)."""
    with executor_conn.cursor() as cur:
        cur.execute("UPDATE hap.resource SET counter_value = 0")
        executor_conn.commit()
