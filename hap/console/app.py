"""The console app (Textual). It reads through ConsoleData and decides through DecisionRunner."""

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Static

from hap.console.model import ConsoleData, DecisionRunner

TITLE = "Ghostface · Human Authority Preflight"


class ConsoleApp(App[None]):
    def __init__(
        self, data: ConsoleData, runner: DecisionRunner, refresh_interval: float = 1.0
    ) -> None:
        super().__init__()
        self._data = data
        self._runner = runner
        self._interval = refresh_interval
        self.status_text = ""

    def compose(self) -> ComposeResult:
        yield Static(TITLE, id="header")
        yield DataTable(id="requests")
        yield Static("", id="detail")
        yield Static("", id="status")

    async def refresh_data(self) -> None:
        return None

    def table_rows(self) -> list[tuple[str, ...]]:
        return []

    @property
    def selected_request_id(self) -> str | None:
        return None

    def visible_text(self) -> str:
        return TITLE
