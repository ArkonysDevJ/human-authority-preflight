"""Pure console model: rows, snapshot, ordering, time left, and the two seams of the app."""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

MAX_ROWS = 50


@dataclass(frozen=True)
class RequestRow:
    request_id: str
    operation: str
    params: dict[str, Any]
    target: str
    status: str
    created_at: datetime
    expires_at: datetime
    result: dict[str, Any] | None
    outcome: str


@dataclass(frozen=True)
class HistoryRow:
    history_id: int
    operation: str
    invoked_at: datetime
    outcome: str


@dataclass(frozen=True)
class Snapshot:
    """One consistent read: the database clock, counters A and B, and the request rows."""

    db_now: datetime
    counters: dict[str, int]
    requests: list[RequestRow]


@dataclass(frozen=True)
class Decision:
    """Result of a decision: ``text`` is the public reason, or the outcome when there is none."""

    ok: bool
    text: str


class ConsoleData(Protocol):
    def snapshot(self) -> Snapshot: ...

    def history(self, request_id: str) -> list[HistoryRow]: ...


class DecisionRunner(Protocol):
    async def decide(self, action: str, request_id: str) -> Decision: ...


def short_id(request_id: str) -> str:
    return request_id[:8]


def order_requests(rows: list[RequestRow]) -> list[RequestRow]:
    """Pending first, then the rest by ``created_at`` descending; at most ``MAX_ROWS``."""
    pending = [r for r in rows if r.status == "pending"]
    rest = [r for r in rows if r.status != "pending"]
    pending.sort(key=lambda r: r.created_at, reverse=True)
    rest.sort(key=lambda r: r.created_at, reverse=True)
    return (pending + rest)[:MAX_ROWS]


def time_left(row: RequestRow, db_now: datetime) -> str:
    """Time until ``expires_at`` on the database clock, while a request can still be acted on."""
    if row.status not in ("pending", "approved"):
        return "-"
    remaining = (row.expires_at - db_now).total_seconds()
    if remaining <= 0:
        return "expired"
    seconds = math.ceil(remaining)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
