"""
Database connection management for HAP.

Provides role-specific connection pools and transaction helpers.
"""

import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row

from hap.config import Config, load_password
from hap.errors import DatabaseError

logger = logging.getLogger(__name__)


def connection_params(config: Config, role: str) -> dict[str, Any]:
    """
    Build keyword arguments for ``psycopg.connect`` as ``role``.

    The password is passed as a separate parameter, never formatted into a URI.

    Raises:
        ValueError: If the role's secret file cannot be read.
    """
    return {
        "host": config.database.host,
        "port": config.database.port,
        "dbname": config.database.name,
        "user": role,
        "password": load_password(config.database.secret_dir, role),
    }

@contextmanager
def get_connection(
    config: Config, role: str
) -> Generator[Connection[dict[str, Any]], None, None]:
    """
    Get a database connection for a role.

    Args:
        config: HAP configuration
        role: Database role (hap_executor, hap_agent, hap_observer)

    Yields:
        psycopg Connection with dict_row factory

    Raises:
        DatabaseError: If connection fails
    """
    params = connection_params(config, role)

    try:
        conn = psycopg.connect(**params, row_factory=dict_row, autocommit=False)
    except psycopg.Error as e:
        # Driver text is not logged: it may echo connection parameters.
        logger.error("Database connection failed for role %s (%s)", role, type(e).__name__)
        raise DatabaseError(f"Failed to connect as {role}") from None

    try:
        yield conn
    except psycopg.Error as e:
        logger.error("Database error for role %s (%s)", role, type(e).__name__)
        raise DatabaseError(f"Failed to connect as {role}") from None
    finally:
        conn.close()


@contextmanager
def transaction(
    conn: Connection[dict[str, Any]], isolation_level: str = "READ COMMITTED"
) -> Generator[Connection[dict[str, Any]], None, None]:
    """
    Context manager for database transactions.

    Args:
        conn: Database connection
        isolation_level: SQL isolation level (default: READ COMMITTED)

    Yields:
        Connection within transaction

    Raises:
        DatabaseError: If transaction fails
    """
    try:
        # Set isolation level and begin transaction
        with conn.cursor() as cur:
            cur.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation_level}")
        with conn.transaction():
            yield conn
    except psycopg.Error as e:
        logger.error(f"Transaction failed: {e}")
        raise DatabaseError("Transaction failed") from e


def execute_query(
    conn: Connection[dict[str, Any]], query: str, params: tuple[Any, ...] | None = None
) -> list[dict[str, Any]]:
    """
    Execute a SELECT query and return results.

    Args:
        conn: Database connection
        query: SQL query
        params: Query parameters (optional)

    Returns:
        List of result rows as dictionaries

    Raises:
        DatabaseError: If query fails
    """
    try:
        with conn.cursor() as cur:
            cur.execute(query, params or ())
            results = cur.fetchall()
            return list(results) if results else []
    except psycopg.Error as e:
        logger.error(f"Query failed: {query}")
        raise DatabaseError("Query execution failed") from e


def execute_command(
    conn: Connection[dict[str, Any]], command: str, params: tuple[Any, ...] | None = None
) -> int:
    """
    Execute an INSERT/UPDATE/DELETE command.

    Args:
        conn: Database connection
        command: SQL command
        params: Command parameters (optional)

    Returns:
        Number of rows affected

    Raises:
        DatabaseError: If command fails
    """
    try:
        with conn.cursor() as cur:
            cur.execute(command, params or ())
            return cur.rowcount
    except psycopg.Error as e:
        logger.error(f"Command failed: {command}")
        raise DatabaseError("Command execution failed") from e
