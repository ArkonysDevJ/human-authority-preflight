"""The console app (Textual). It reads through ConsoleData and decides through DecisionRunner.

Nothing here touches the database, a child process or the host clock: time left is computed
from the database clock of the last snapshot. Errors from either seam are shown as
``unavailable`` and logged by exception class only, never by message.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Any

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.timer import Timer
from textual.widgets import DataTable, Static

from hap.console.ghost import MIN_WIDTH, ghost_art, ghost_blink_art, ghost_color
from hap.console.model import (
    ConsoleData,
    Decision,
    DecisionRunner,
    HistoryRow,
    RequestRow,
    order_requests,
    short_id,
    time_left,
)

logger = logging.getLogger(__name__)

TITLE = "Ghostface · Human Authority Preflight"
HELP = "↑↓ select   a approve   d deny   r refresh   q quit   (y confirms)"
COLUMNS = ("Id", "Operation", "Params", "Target", "Status", "Left", "Last outcome")
UNAVAILABLE = "unavailable"


def _compact(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _utc(moment: datetime) -> str:
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC)
    return f"{moment:%Y-%m-%d %H:%M:%S} UTC"


class ConsoleApp(App[None]):
    """The human console: a request table, a detail pane and a one-key decision."""

    CSS = """
    #header { height: 1; background: $primary; color: $text; padding: 0 1; }
    #main { height: 1fr; }
    #requests { width: 1fr; height: 1fr; }
    #ghost { width: 20; height: 1fr; padding: 0 1; color: $text-muted; }
    #detail { height: 10; border: round $primary; padding: 0 1; }
    #status { height: 1; padding: 0 1; }
    #help { height: 1; color: $text-muted; padding: 0 1; }
    """

    def __init__(
        self,
        data: ConsoleData,
        runner: DecisionRunner,
        refresh_interval: float = 1.0,
        blink_interval: float | None = 5.0,
        blink_duration: float = 0.15,
    ) -> None:
        super().__init__()
        self._data = data
        self._runner = runner
        self._interval = refresh_interval
        self._blink_interval = blink_interval
        self._blink_duration = blink_duration
        self._unblink_timer: Timer | None = None
        self._ghost_key: tuple[str | None, str | None] = (None, None)
        self._rows: list[RequestRow] = []
        self._db_now: datetime | None = None
        self._table_data: list[tuple[str, ...]] = []
        self._header_text = TITLE
        self._detail_text = ""
        self._awaiting: tuple[str, str] | None = None
        self._refreshing = False
        self.status_text = ""
        self.ghost_text = ghost_art(None)

    # -- layout ----------------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Static(self._header_text, id="header", markup=False)
        with Horizontal(id="main"):
            yield DataTable(id="requests", cursor_type="row", zebra_stripes=True)
            yield Static(self.ghost_text, id="ghost", markup=False)
        yield Static("", id="detail", markup=False)
        yield Static("", id="status", markup=False)
        yield Static(HELP, id="help", markup=False)

    async def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_columns(*COLUMNS)
        table.focus()
        self._place_ghost(self.size.width)
        self.query_one("#ghost", Static).styles.color = ghost_color(None)
        await self.refresh_data()
        self.set_interval(self._interval, self.refresh_data)
        if self._blink_interval is not None:
            self.set_interval(self._blink_interval, self.blink)

    def _place_ghost(self, width: int) -> None:
        """The ghost is decoration: it disappears when the terminal is narrower than MIN_WIDTH."""
        self.query_one("#ghost", Static).display = width >= MIN_WIDTH

    def on_resize(self, event: events.Resize) -> None:
        self._place_ghost(event.size.width)

    # -- reading ---------------------------------------------------------------------------

    @property
    def selected_request_id(self) -> str | None:
        row = self.query_one(DataTable).cursor_row
        if 0 <= row < len(self._rows):
            return self._rows[row].request_id
        return None

    def table_rows(self) -> list[tuple[str, ...]]:
        return list(self._table_data)

    def visible_text(self) -> str:
        """Every text the screen shows, for tests: header, table, detail and status bar."""
        table = "\n".join("  ".join(cells) for cells in self._table_data)
        return "\n".join([self._header_text, table, self._detail_text, self.status_text])

    def _set_status(self, text: str) -> None:
        self.status_text = text
        self.query_one("#status", Static).update(text)

    async def refresh_data(self) -> None:
        """Read a snapshot (blocking calls run in a thread) and redraw."""
        if self._refreshing:
            return
        self._refreshing = True
        try:
            try:
                snapshot = await asyncio.to_thread(self._data.snapshot)
            except Exception as e:
                logger.error("Read failed (%s)", type(e).__name__)
                self._set_status(UNAVAILABLE)
                return
            self._apply(snapshot.db_now, snapshot.counters, snapshot.requests)
            await self._update_detail()
        finally:
            self._refreshing = False

    def _apply(self, db_now: datetime, counters: dict[str, int], rows: list[RequestRow]) -> None:
        previous = self.selected_request_id
        self._db_now = db_now
        self._rows = order_requests(rows)
        self._header_text = (
            f"{TITLE}   DB clock {_utc(db_now)}   "
            f"A={counters.get('A', 0)} B={counters.get('B', 0)}"
        )
        self.query_one("#header", Static).update(self._header_text)
        self._table_data = [
            (
                short_id(r.request_id),
                r.operation,
                _compact(r.params),
                r.target,
                r.status,
                time_left(r, db_now),
                r.outcome,
            )
            for r in self._rows
        ]
        table = self.query_one(DataTable)
        table.clear()
        for r, cells in zip(self._rows, self._table_data, strict=True):
            table.add_row(*(Text(c) for c in cells), key=r.request_id)
        if previous is not None:
            for index, r in enumerate(self._rows):
                if r.request_id == previous:
                    table.move_cursor(row=index)
                    break

    async def _update_detail(self) -> None:
        request_id = self.selected_request_id
        row = next((r for r in self._rows if r.request_id == request_id), None)
        if row is None:
            self._detail_text = "No request selected."
        else:
            history: list[HistoryRow] = []
            try:
                history = await asyncio.to_thread(self._data.history, row.request_id)
            except Exception as e:
                logger.error("History read failed (%s)", type(e).__name__)
            lines = [
                f"Request {row.request_id}",
                f"{row.operation} on {row.target}   status: {row.status}",
                f"Params: {_compact(row.params)}",
                f"Result: {_compact(row.result) if row.result is not None else '-'}",
                "History:",
                *(
                    f"  #{h.history_id} {_utc(h.invoked_at)} {h.operation} {h.outcome}"
                    for h in history
                ),
            ]
            self._detail_text = "\n".join(lines)
        self.query_one("#detail", Static).update(self._detail_text)
        status = row.status if row is not None else None
        key = (row.request_id if row is not None else None, status)
        if key != self._ghost_key or self._unblink_timer is None:
            # A new selection or status shows the open eyes at once, even in the middle of a blink.
            self._ghost_key = key
            self._cancel_unblink()
            self._show_ghost(ghost_art(status), status)

    # -- the ghost -------------------------------------------------------------------------

    def _ghost_status(self) -> str | None:
        return self._ghost_key[1]

    def _show_ghost(self, text: str, status: str | None) -> None:
        self.ghost_text = text
        ghost = self.query_one("#ghost", Static)
        ghost.update(text)
        ghost.styles.color = ghost_color(status)

    def _cancel_unblink(self) -> None:
        if self._unblink_timer is not None:
            self._unblink_timer.stop()
            self._unblink_timer = None

    def blink(self) -> None:
        """Close the ghost's eyes for ``blink_duration`` seconds. Only the ghost panel changes."""
        if not self.query_one("#ghost", Static).display:
            return
        status = self._ghost_status()
        self._show_ghost(ghost_blink_art(status), status)
        self._cancel_unblink()
        self._unblink_timer = self.set_timer(self._blink_duration, self.unblink)

    def unblink(self) -> None:
        """Open the ghost's eyes again."""
        self._cancel_unblink()
        status = self._ghost_status()
        self._show_ghost(ghost_art(status), status)

    async def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        await self._update_detail()

    # -- keys ------------------------------------------------------------------------------

    async def on_key(self, event: events.Key) -> None:
        key = event.key
        if self._awaiting is not None:
            action, request_id = self._awaiting
            self._awaiting = None
            event.stop()
            event.prevent_default()
            if key == "y":
                await self._decide(action, request_id)
            else:
                self._set_status("Cancelled")
            return
        if key in ("a", "d"):
            event.stop()
            self._ask(key)
        elif key == "r":
            event.stop()
            await self.refresh_data()
        elif key == "q":
            event.stop()
            self.exit()

    def _ask(self, key: str) -> None:
        action = "approve" if key == "a" else "deny"
        request_id = self.selected_request_id
        row = next((r for r in self._rows if r.request_id == request_id), None)
        if row is None:
            self._set_status("No request selected")
        elif row.status != "pending":
            self._set_status(f"Not pending ({row.status}): nothing to {action}")
        else:
            self._awaiting = (action, row.request_id)
            self._set_status(
                f"{action.capitalize()} {short_id(row.request_id)}? Press y to confirm; "
                "any other key cancels"
            )

    async def _decide(self, action: str, request_id: str) -> None:
        try:
            decision = await self._runner.decide(action, request_id)
        except Exception as e:
            logger.error("Decision failed (%s)", type(e).__name__)
            decision = Decision(False, UNAVAILABLE)
        self._set_status(f"{action} {short_id(request_id)}: {decision.text}")
        await self.refresh_data()
