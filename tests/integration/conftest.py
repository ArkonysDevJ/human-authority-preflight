"""
Pytest fixtures for integration tests.
"""

import os
from pathlib import Path

import psycopg
import pytest

from hap.config import Config, DatabaseConfig


@pytest.fixture(scope="session")
def config() -> Config:
    """
    Load HAP configuration from environment.

    Returns:
        HAP configuration
    """
    secret_dir = Path(os.getenv("HAP_SECRET_DIR", "/run/secrets"))

    db_config = DatabaseConfig(
        host=os.getenv("HAP_DB_HOST", "localhost"),
        port=int(os.getenv("HAP_DB_PORT", "5432")),
        name=os.getenv("HAP_DB_NAME", "hap"),
        secret_dir=secret_dir,
    )

    return Config(
        database=db_config, request_ttl_seconds=int(os.getenv("HAP_REQUEST_TTL_SECONDS", "90"))
    )


@pytest.fixture
def executor_conn(config: Config) -> psycopg.Connection:
    """
    Get a connection as hap_executor.

    Args:
        config: HAP configuration

    Yields:
        Database connection

    """
    password_file = config.database.secret_dir / "hap_executor_password"
    if not password_file.exists():
        password_file = config.database.secret_dir / "hap_executor.txt"

    password = password_file.read_text().strip()

    conn_str = (
        f"postgresql://hap_executor:{password}@"
        f"{config.database.host}:{config.database.port}/{config.database.name}"
    )

    conn = psycopg.connect(conn_str, autocommit=False)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def agent_conn(config: Config) -> psycopg.Connection:
    """
    Get a connection as hap_agent.

    Args:
        config: HAP configuration

    Yields:
        Database connection
    """
    password_file = config.database.secret_dir / "hap_agent_password"
    if not password_file.exists():
        password_file = config.database.secret_dir / "hap_agent.txt"

    password = password_file.read_text().strip()

    conn_str = (
        f"postgresql://hap_agent:{password}@"
        f"{config.database.host}:{config.database.port}/{config.database.name}"
    )

    conn = psycopg.connect(conn_str, autocommit=False)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def reset_counters(executor_conn: psycopg.Connection) -> None:
    """
    Reset counters to 0 before each test.

    Args:
        executor_conn: Executor connection
    """
    with executor_conn.cursor() as cur:
        cur.execute("UPDATE hap.resource SET counter_value = 0")
        executor_conn.commit()
