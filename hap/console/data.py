"""Read-only access to the HAP tables as the viewer role."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import psycopg

from hap.config import Config
from hap.console.model import HistoryRow, Snapshot


class PgConsoleData:
    def __init__(
        self,
        config: Config,
        role: str,
        *,
        bootstrap_user: str = "postgres",
        connect: Callable[..., Any] = psycopg.connect,
    ) -> None:
        self._config = config
        self._role = role

    def snapshot(self) -> Snapshot:
        return Snapshot(db_now=datetime.min, counters={}, requests=[])

    def history(self, request_id: str) -> list[HistoryRow]:
        return []
