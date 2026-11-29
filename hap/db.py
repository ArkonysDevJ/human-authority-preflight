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
from hap.errors import DatabaseError, IndeterminateError, RolledBackError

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


_ISOLATION_LEVELS = {
    "READ COMMITTED": psycopg.IsolationLevel.READ_COMMITTED,
    "REPEATABLE READ": psycopg.IsolationLevel.REPEATABLE_READ,
    "SERIALIZABLE": psycopg.IsolationLevel.SERIALIZABLE,
}


LOCK_NOT_AVAILABLE = "55P03"


def _rollback(conn: Connection[dict[str, Any]]) -> bool:
    """Roll back and report whether the rollback is confirmed."""
    try:
        if conn.closed or conn.broken:
            return False
        conn.rollback()
        return True
    except psycopg.Error:
        logger.error("Rollback failed")
        return False


@contextmanager
def transaction(
    conn: Connection[dict[str, Any]], isolation_level: str = "READ COMMITTED"
) -> Generator[Connection[dict[str, Any]], None, None]:
    """
    Own one outer transaction: set isolation, run the block, commit explicitly.

    The isolation level is set on the connection before the transaction begins, so no
    ``SET TRANSACTION`` statement opens an implicit transaction. The commit happens when
    the block exits normally. Callers must build their reply after this context exits.

    Args:
        conn: Database connection, with no transaction in progress
        isolation_level: SQL isolation level (default: READ COMMITTED)

    Yields:
        The same connection, inside the transaction

    Raises:
        DatabaseError: If the transaction cannot start or a statement fails
        RolledBackError: If the database reported an error at commit (rolled back)
        IndeterminateError: If the result of the commit is unknown
    """
    try:
        level = _ISOLATION_LEVELS[isolation_level]
    except KeyError:
        raise DatabaseError("Unsupported isolation level") from None

    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise DatabaseError("Transaction already in progress")

    try:
        conn.isolation_level = level
    except psycopg.Error:
        raise DatabaseError("Transaction failed") from None

    try:
        yield conn
    except (psycopg.Error, DatabaseError) as e:
        # A database failure before commit. The category (SQLSTATE) is kept for the
        # caller; the rollback decides what may be claimed.
        sqlstate = getattr(e, "sqlstate", None)
        confirmed = _rollback(conn)
        logger.error("Transaction failed (%s, %s)", type(e).__name__, sqlstate)
        if not confirmed:
            # The result cannot be known from here: do not infer "no effect".
            raise IndeterminateError("Rollback not confirmed") from None
        raise RolledBackError(
            "Transaction rolled back", lock_timeout=sqlstate == LOCK_NOT_AVAILABLE
        ) from None
    except BaseException:
        _rollback(conn)
        raise

    try:
        conn.commit()
    except psycopg.Error as e:
        if conn.closed or conn.broken or e.sqlstate is None:
            # The server may or may not have committed: do not claim either.
            logger.error("Commit result unknown (%s)", type(e).__name__)
            raise IndeterminateError("Commit result unknown") from None
        _rollback(conn)
        logger.error("Commit rejected, rolled back (%s)", e.sqlstate)
        raise RolledBackError("Transaction rolled back at commit") from None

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
        logger.error("Query failed (%s)", e.sqlstate)
        raise DatabaseError("Query execution failed", sqlstate=e.sqlstate) from None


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
        logger.error("Command failed (%s)", e.sqlstate)
        raise DatabaseError("Command execution failed", sqlstate=e.sqlstate) from None
