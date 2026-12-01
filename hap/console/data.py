"""Read-only access to the HAP tables as the viewer role.

The connection is read-only, every refresh is one transaction of SELECT statements, and time
comes from the database clock (``clock_timestamp()``). Errors are not translated here: the app
shows ``unavailable`` and logs only the exception class.
"""

import logging
import threading
from collections.abc import Callable
from typing import Any

import psycopg
from psycopg.rows import dict_row

from hap.config import Config
from hap.console.model import MAX_ROWS, HistoryRow, RequestRow, Snapshot
from hap.console.roles import validate_read_role
from hap.db import connection_params

logger = logging.getLogger(__name__)

SQL_NOW = "SELECT clock_timestamp() AS db_now"
SQL_COUNTERS = "SELECT counter_name, counter_value FROM hap.resource ORDER BY counter_name"
SQL_REQUESTS = (
    "SELECT request_id::text AS request_id, operation, params, target, status, created_at, "
    "expires_at, result, outcome FROM hap.requests "
    f"ORDER BY (status = 'pending') DESC, created_at DESC LIMIT {MAX_ROWS}"
)
SQL_HISTORY = (
    "SELECT history_id, operation, invoked_at, outcome FROM hap.invocation_history "
    "WHERE request_id = %s::uuid ORDER BY history_id ASC"
)


class PgConsoleData:
    """``ConsoleData`` backed by PostgreSQL, as one read-only role."""

    def __init__(
        self,
        config: Config,
        role: str,
        *,
        bootstrap_user: str = "postgres",
        connect: Callable[..., Any] = psycopg.connect,
    ) -> None:
        validate_read_role(role, bootstrap_user)  # before any secret file is read
        self._config = config
        self._role = role
        self._connect = connect
        self._conn: Any = None
        self._lock = threading.Lock()

    def _connection(self) -> Any:
        if self._conn is None or getattr(self._conn, "closed", False):
            params = connection_params(self._config, self._role)
            conn = self._connect(**params, row_factory=dict_row, autocommit=False)
            conn.read_only = True
            self._conn = conn
        return self._conn

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception as e:
                logger.error("Closing the read connection failed (%s)", type(e).__name__)

    def snapshot(self) -> Snapshot:
        with self._lock:
            try:
                conn = self._connection()
                now = conn.execute(SQL_NOW).fetchall()[0]["db_now"]
                counters = {
                    str(r["counter_name"]): int(r["counter_value"])
                    for r in conn.execute(SQL_COUNTERS).fetchall()
                }
                requests = [
                    RequestRow(
                        request_id=str(r["request_id"]),
                        operation=str(r["operation"]),
                        params=r["params"],
                        target=str(r["target"]),
                        status=str(r["status"]),
                        created_at=r["created_at"],
                        expires_at=r["expires_at"],
                        result=r["result"],
                        outcome=str(r["outcome"]),
                    )
                    for r in conn.execute(SQL_REQUESTS).fetchall()
                ]
                conn.commit()
            except Exception:
                self._drop()
                raise
            return Snapshot(db_now=now, counters=counters, requests=requests)

    def history(self, request_id: str) -> list[HistoryRow]:
        with self._lock:
            try:
                conn = self._connection()
                rows = conn.execute(SQL_HISTORY, (request_id,)).fetchall()
                conn.commit()
            except Exception:
                self._drop()
                raise
            return [
                HistoryRow(
                    history_id=int(r["history_id"]),
                    operation=str(r["operation"]),
                    invoked_at=r["invoked_at"],
                    outcome=str(r["outcome"]),
                )
                for r in rows
            ]
