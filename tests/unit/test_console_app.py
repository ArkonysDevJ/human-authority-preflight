"""N1: the console app with Textual's Pilot, headless, against fakes. No database, no child."""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from hap.config import Config, DatabaseConfig
from hap.console.app import TITLE, ConsoleApp
from hap.console.data import PgConsoleData
from hap.console.model import Decision, HistoryRow, RequestRow, Snapshot

NOW = datetime(2030, 1, 1, 12, 0, 0, tzinfo=UTC)  # far from the host clock on purpose
SECRET = "Tr0ub4dor&3-viewer-secret"


def rid(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-000000000000"


def make(n: int, status: str, age: int, left: int = 60, outcome: str = "created") -> RequestRow:
    created = NOW - timedelta(seconds=age)
    return RequestRow(
        request_id=rid(n),
        operation="increment",
        params={"counter": "A"},
        target="A",
        status=status,
        created_at=created,
        expires_at=NOW + timedelta(seconds=left),
        result={"counter": "A", "value": 1} if status == "executed" else None,
        outcome=outcome,
    )


class FakeData:
    def __init__(self, rows: list[RequestRow], now: datetime = NOW) -> None:
        self.rows = rows
        self.now = now
        self.history_calls: list[str] = []

    def snapshot(self) -> Snapshot:
        return Snapshot(db_now=self.now, counters={"A": 3, "B": 1}, requests=list(self.rows))

    def history(self, request_id: str) -> list[HistoryRow]:
        self.history_calls.append(request_id)
        return [
            HistoryRow(1, "increment", NOW - timedelta(seconds=30), "created"),
            HistoryRow(2, "increment", NOW - timedelta(seconds=10), "read"),
        ]


APPROVED = Decision(True, "approved")


class FakeRunner:
    def __init__(self, decision: Decision | Exception = APPROVED) -> None:
        self.decision = decision
        self.calls: list[tuple[str, str]] = []

    async def decide(self, action: str, request_id: str) -> Decision:
        self.calls.append((action, request_id))
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision


def app_for(
    rows: list[RequestRow], runner: FakeRunner | None = None
) -> tuple[ConsoleApp, FakeRunner, FakeData]:
    data = FakeData(rows)
    fake = runner or FakeRunner()
    return ConsoleApp(data, fake, refresh_interval=3600.0), fake, data


async def test_table_lists_pending_first_then_newest_first() -> None:
    rows = [
        make(1, "executed", age=500),
        make(2, "pending", age=100),
        make(3, "denied", age=20),
        make(4, "pending", age=200),
    ]
    app, _, _ = app_for(rows)
    async with app.run_test(size=(140, 40)):
        ids = [row[0] for row in app.table_rows()]
    assert ids == [rid(2)[:8], rid(4)[:8], rid(3)[:8], rid(1)[:8]]


async def test_table_is_limited_to_fifty_rows() -> None:
    rows = [make(i, "executed", age=i) for i in range(1, 70)]
    app, _, _ = app_for(rows)
    async with app.run_test(size=(140, 40)):
        assert len(app.table_rows()) == 50


async def test_time_left_comes_from_the_injected_database_clock() -> None:
    rows = [
        make(1, "pending", age=10, left=90),
        make(2, "approved", age=20, left=5),
        make(3, "pending", age=30, left=-4),
        make(4, "executed", age=40, left=50),
    ]
    app, _, _ = app_for(rows)
    async with app.run_test(size=(140, 40)):
        by_id = {row[0]: row for row in app.table_rows()}
    left = {k: v[5] for k, v in by_id.items()}
    assert left[rid(1)[:8]] == "01:30"
    assert left[rid(2)[:8]] == "00:05"
    assert left[rid(3)[:8]] == "expired"
    assert left[rid(4)[:8]] == "-"


async def test_header_shows_title_database_clock_and_counters() -> None:
    app, _, _ = app_for([make(1, "pending", age=1)])
    async with app.run_test(size=(140, 40)):
        text = app.visible_text()
    assert TITLE in text
    assert "2030-01-01 12:00:00" in text
    assert "A=3" in text
    assert "B=1" in text


async def test_detail_pane_shows_full_id_params_result_and_history_in_order() -> None:
    app, _, data = app_for([make(1, "executed", age=10, outcome="executed")])
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        text = app.visible_text()
    assert rid(1) in text
    assert '"counter": "A"' in text or "counter" in text
    assert "value" in text
    assert text.index("created") < text.index("read")
    assert data.history_calls and data.history_calls[-1] == rid(1)


async def test_approve_then_y_calls_the_runner_with_approve_and_the_id() -> None:
    app, runner, _ = app_for([make(7, "pending", age=5)])
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("a")
        assert runner.calls == []  # the confirmation key has not been pressed yet
        await pilot.press("y")
        await pilot.pause()
    assert runner.calls == [("approve", rid(7))]
    assert "approved" in app.status_text


async def test_deny_then_y_calls_the_runner_with_deny_and_the_id() -> None:
    app, runner, _ = app_for([make(8, "pending", age=5)], FakeRunner(Decision(True, "denied")))
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("d")
        await pilot.press("y")
        await pilot.pause()
    assert runner.calls == [("deny", rid(8))]
    assert "denied" in app.status_text


async def test_approve_on_a_non_pending_request_does_nothing_and_says_so() -> None:
    app, runner, _ = app_for([make(1, "pending", age=1), make(2, "executed", age=50)])
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("down")
        await pilot.pause()
        assert app.selected_request_id == rid(2)
        await pilot.press("a")
        await pilot.press("y")
        await pilot.pause()
    assert runner.calls == []
    assert "not pending" in app.status_text.lower()


async def test_approve_followed_by_another_key_does_nothing() -> None:
    app, runner, _ = app_for([make(1, "pending", age=1)])
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("a")
        await pilot.press("n")
        await pilot.press("y")  # a stray y after the cancel must not act
        await pilot.pause()
    assert runner.calls == []
    assert "cancel" in app.status_text.lower()


async def test_a_reply_with_a_reason_is_shown() -> None:
    app, runner, _ = app_for([make(1, "pending", age=1)], FakeRunner(Decision(False, "expired")))
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("a")
        await pilot.press("y")
        await pilot.pause()
    assert runner.calls == [("approve", rid(1))]
    assert "expired" in app.status_text


async def test_a_failing_runner_shows_unavailable_and_no_internal_text() -> None:
    boom = RuntimeError("Traceback /srv/secrets/hap_decider password=hunter2")
    app, _, _ = app_for([make(1, "pending", age=1)], FakeRunner(boom))
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("a")
        await pilot.press("y")
        await pilot.pause()
        text = app.visible_text()
    assert "unavailable" in app.status_text
    for leaked in ("Traceback", "/srv/secrets", "hunter2", "RuntimeError"):
        assert leaked not in text


async def test_refresh_key_reads_again_and_q_quits() -> None:
    app, _, data = app_for([make(1, "pending", age=1)])
    async with app.run_test(size=(140, 40)) as pilot:
        data.rows = [make(1, "pending", age=1), make(2, "pending", age=2)]
        await pilot.press("r")
        await pilot.pause()
        assert len(app.table_rows()) == 2
        await pilot.press("q")
    assert not app.is_running


async def test_a_source_failure_shows_unavailable_and_keeps_the_app_alive() -> None:
    class Broken:
        def snapshot(self) -> Snapshot:
            raise RuntimeError(f"connection failed password={SECRET}")

        def history(self, request_id: str) -> list[HistoryRow]:
            return []

    app = ConsoleApp(Broken(), FakeRunner(), refresh_interval=3600.0)
    async with app.run_test(size=(140, 40)):
        assert "unavailable" in app.status_text
        assert SECRET not in app.visible_text()


async def test_a_password_from_the_secret_file_never_reaches_a_screen_or_a_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    (tmp_path / "hap_viewer").write_text(SECRET)
    config = Config(
        database=DatabaseConfig(host="dbhost", port=5432, name="hap", secret_dir=tmp_path),
        request_ttl_seconds=90,
    )
    seen: list[dict[str, Any]] = []

    def failing_connect(**kwargs: Any) -> Any:
        seen.append(kwargs)
        raise RuntimeError(f"FATAL: password authentication failed ({kwargs['password']})")

    data = PgConsoleData(config, "hap_viewer", connect=failing_connect)
    app = ConsoleApp(data, FakeRunner(), refresh_interval=3600.0)
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("r")
        await pilot.pause()
        screen_text = app.visible_text()
        svg = app.export_screenshot()
    assert seen, "the data source never tried to connect"
    assert seen[0]["user"] == "hap_viewer"
    assert seen[0]["password"] == SECRET
    assert "unavailable" in screen_text
    assert SECRET not in screen_text
    assert SECRET not in svg
    assert SECRET not in caplog.text
