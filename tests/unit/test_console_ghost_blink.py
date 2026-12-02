"""N1: the ghost blinks: blink frames, blink and unblink, no timer in these tests."""

import inspect
from typing import Any

import pytest
from textual.color import Color
from textual.widgets import Static

import hap.console.ghost as ghost
from hap.console.app import ConsoleApp
from tests.unit.test_console_app import FakeData, FakeRunner, make, rid

STATUSES = ("idle", "pending", "approved", "executed", "denied", "expired", "failed")

# Annex B of the work order, with the empty line and the caption, written out literally.
EXPECTED_BLINK = {
    "idle": "\n".join(
        (
            "⠀⠀⠀⠀⠀⢀⢴⣽⣯⡦⡀⠀⠀⠀⠀⠀",
            "⠀⠀⠀⢀⢴⠽⠟⠛⠛⠻⠯⡦⡀⠀⠀⠀",
            "⠀⢀⢽⡇⠀⠀⠀⠀⠀⠀⠀⠀⢸⡯⡀⠀",
            "⢀⢵⢿⡇⠉⠉⠉⠀⠀⠉⠉⠉⢸⡿⡮⡀",
            "⠀⢙⢿⣿⢿⣷⢶⣶⣶⡶⣾⡿⣿⡿⡋⠀",
            "⠀⠀⢝⣿⢿⣿⢿⣿⣿⡿⣿⡿⣿⡫⠀⠀",
            "⠀⠀⢙⢅⢑⣿⢅⢽⡯⡨⣿⡊⡨⡋⠀⠀",
            "⠀⠀⠐⠅⠀⢽⠁⢽⡯⠈⡯⠀⠨⠂⠀⠀",
            "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
            "",
            "   watching",
        )
    ),
    "pending": "\n".join(
        (
            "⠀⠀⠀⠀⠀⣠⣶⣿⣿⣶⣄⠀⠀⠀⠀⠀",
            "⠀⠀⠀⣠⣾⠿⠟⠛⠛⠻⠿⣷⣄⠀⠀⠀",
            "⠀⢠⣿⡇⣀⣀⣀⠀⠀⣀⣀⣀⢸⣿⡄⠀",
            "⢠⣿⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⢸⣿⣿⡄",
            "⠈⢻⣿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⣿⡟⠁",
            "⠀⠈⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁⠀",
            "⠀⠀⢹⣿⢻⣿⢟⢿⡿⡻⣿⡟⣿⡏⠀⠀",
            "⠀⠀⠘⡏⠈⣿⠃⢽⡯⠘⣿⠁⢹⠃⠀⠀",
            "⠀⠀⠀⠁⠀⠝⠀⢸⡇⠀⠫⠀⠈⠀⠀⠀",
            "",
            "   vigilant",
        )
    ),
    "approved": "\n".join(
        (
            "⠀⠀⠀⠀⠀⢠⣴⣿⣿⣦⡄⠀⠀⠀⠀⠀",
            "⠀⠀⠀⢠⣼⠿⠟⠛⠛⠻⠿⣧⡄⠀⠀⠀",
            "⠀⢀⢽⡇⢀⣀⡀⠀⠀⢀⣀⡀⢸⡯⡀⠀",
            "⢀⢽⣿⡇⠁⠀⠈⠀⠀⠁⠀⠈⢸⣿⡯⡀",
            "⠈⢙⢿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⡿⡋⠁",
            "⠀⠀⢽⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡯⠀⠀",
            "⠀⠀⢙⢕⢑⣿⢅⢽⡯⡨⣿⡊⡪⡋⠀⠀",
            "⠀⠀⠐⠅⠀⢽⠁⢽⡯⠈⡯⠀⠨⠂⠀⠀",
            "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
            "",
            "   sanctioned",
        )
    ),
    "executed": "\n".join(
        (
            "⠀⠀⠀⠀⠀⢀⢔⢕⡪⡢⡀⠀⠀⠀⠀⠀",
            "⠀⠀⠀⢀⢔⠕⠕⠑⠊⠪⠪⡢⡀⠀⠀⠀",
            "⠀⢀⢕⠅⠀⠀⠀⠀⠀⠀⠀⠀⠨⡪⡀⠀",
            "⢀⢕⢕⠅⠐⠒⠂⠀⠀⠐⠒⠂⠨⡪⡪⡀",
            "⠀⢑⢕⢕⢕⢕⢔⢔⡢⡢⡪⡪⡪⡪⡊⠀",
            "⠀⠀⢕⢕⢕⢕⢕⢕⡪⡪⡪⡪⡪⡪⠀⠀",
            "⠀⠀⢑⢕⢑⢕⢅⢕⡪⡨⡪⡊⡪⡊⠀⠀",
            "⠀⠀⠐⠅⠀⢕⠁⢕⡪⠈⡪⠀⠨⠂⠀⠀",
            "⠀⠀⠀⠁⠀⠕⠀⢐⡂⠀⠪⠀⠈⠀⠀⠀",
            "",
            "   fulfilled",
        )
    ),
    "denied": "\n".join(
        (
            "⠀⠀⠀⠀⠀⢠⣶⣿⣿⣶⡄⠀⠀⠀⠀⠀",
            "⠀⠀⠀⢠⣾⠿⠟⠛⠛⠻⠿⣷⡄⠀⠀⠀",
            "⠀⢠⣿⡇⣀⣀⣀⡀⢀⣀⣀⣀⢸⣿⡄⠀",
            "⢠⣽⣿⡇⠀⠀⠀⠀⠀⠀⠀⠀⢸⣿⣯⡄",
            "⠈⢹⣿⣿⣿⣷⣶⣶⣶⣶⣾⣿⣿⣿⡏⠁",
            "⠀⠈⢿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⡿⠁⠀",
            "⠀⠀⢹⢷⢻⣿⢅⢽⡯⡨⣿⡟⡾⡏⠀⠀",
            "⠀⠀⠘⠍⠈⢽⠃⢽⡯⠘⡯⠁⠩⠃⠀⠀",
            "⠀⠀⠀⠁⠀⠝⠀⢸⡇⠀⠫⠀⠈⠀⠀⠀",
            "",
            "   refused",
        )
    ),
    "expired": "\n".join(
        (
            "⠀⠀⠀⠀⠀⠀⢐⠍⠩⡂⠀⠀⠀⠀⠀⠀",
            "⠀⠀⠀⠀⠄⠕⠑⠁⠈⠊⠪⠠⠀⠀⠀⠀",
            "⠀⠀⠅⠅⡠⠀⢄⠀⠀⡠⠀⢄⠨⠨⠀⠀",
            "⠠⢆⠅⠅⠈⠐⠁⠀⠀⠈⠂⠁⠨⠨⡰⠄",
            "⠀⠡⠅⠅⠕⢔⢔⠄⠠⡢⡢⠪⠨⠨⠌⠀",
            "⠀⠀⡁⠅⠕⢕⢕⠅⠨⡪⡪⠪⠨⢈⠀⠀",
            "⠀⠀⠑⠥⢃⢕⠁⠅⠨⠈⡪⡘⠬⠊⠀⠀",
            "⠀⠀⠈⠅⠀⢇⠁⠁⠈⠈⡸⠀⠨⠁⠀⠀",
            "⠀⠀⠀⠀⠀⠁⠀⠐⠂⠀⠈⠀⠀⠀⠀⠀",
            "",
            "   dissolved",
        )
    ),
    "failed": "\n".join(
        (
            "⠀⠀⠀⠀⠀⣠⣤⣭⣧⣴⣄⠀⠀⠀⠀⠀",
            "⠀⠀⠀⠠⠼⠶⠗⠓⠒⠳⠷⡶⢄⠀⠀⠀",
            "⠀⢠⣚⡇⡀⣀⢀⠀⠀⠀⠀⠀⢘⣟⡀⠀",
            "⢠⢭⣭⡅⠈⠉⠁⠀⠀⠀⠉⠁⢨⣭⣤⠄",
            "⠈⢱⡲⠷⠷⡶⠆⠠⠀⠶⠶⡶⠷⠷⡒⠁",
            "⠀⠈⣚⣟⣟⠋⢀⣟⣃⠈⢟⣛⣟⢿⠀⠀",
            "⠀⠀⢨⣭⠉⢠⢍⢭⣯⠥⠈⡀⢭⠅⠀⠀",
            "⠀⠀⠐⠌⠈⡲⠁⢴⡶⠈⢷⠀⢡⠀⠀⠀",
            "⠀⠀⠀⠁⠀⠚⠀⢸⡂⠀⠙⠀⠈⠀⠀⠀",
            "",
            "   disturbed",
        )
    ),
}


def need(*names: str) -> None:
    for name in names:
        assert hasattr(ghost, name), name


def build(rows: list[Any]) -> tuple[ConsoleApp, FakeRunner]:
    """An app with no timer at all; a blink lasts until unblink() is called."""
    assert hasattr(ConsoleApp, "blink") and hasattr(ConsoleApp, "unblink")
    parameters = inspect.signature(ConsoleApp).parameters
    assert "blink_interval" in parameters and "blink_duration" in parameters
    runner = FakeRunner()
    app = ConsoleApp(
        FakeData(rows), runner, refresh_interval=3600.0, blink_interval=None, blink_duration=3600.0
    )
    return app, runner


def panel(app: ConsoleApp) -> str:
    return str(app.query_one("#ghost", Static).content)


def rows() -> list[Any]:
    return [make(1, "pending", age=10), make(2, "denied", age=20)]


@pytest.mark.parametrize("status", STATUSES)
def test_blink_art_is_the_annex_b_frame_plus_caption(status: str) -> None:
    need("ghost_blink_art")
    assert ghost.ghost_blink_art(status) == EXPECTED_BLINK[status]


@pytest.mark.parametrize("status", STATUSES)
def test_blink_frames_have_nine_rows_of_16_braille_characters(status: str) -> None:
    need("BLINK")
    frame = ghost.BLINK[status]
    assert len(frame) == 9
    for row in frame:
        assert len(row) == 16
        assert all("\u2800" <= ch <= "\u28ff" for ch in row), row


def test_unknown_status_and_none_blink_as_idle() -> None:
    need("ghost_blink_art")
    assert ghost.ghost_blink_art(None) == ghost.ghost_blink_art("idle")
    assert ghost.ghost_blink_art("unknown") == ghost.ghost_blink_art("idle")


@pytest.mark.parametrize("status", STATUSES)
def test_blink_and_art_differ_only_in_rows_3_and_4(status: str) -> None:
    need("BLINK")
    for index, (open_row, shut_row) in enumerate(
        zip(ghost.ART[status], ghost.BLINK[status], strict=True)
    ):
        if index in (2, 3):
            continue
        assert open_row == shut_row, (status, index + 1)


def test_expired_does_not_blink() -> None:
    need("BLINK")
    assert ghost.BLINK["expired"] == ghost.ART["expired"]


async def test_blink_shows_the_blink_art_and_unblink_the_open_art_in_the_same_colour() -> None:
    need("ghost_blink_art")
    app, _ = build(rows())
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        widget = app.query_one("#ghost", Static)
        colour = Color.parse(ghost.ghost_color("pending"))
        assert panel(app) == ghost.ghost_art("pending")
        app.blink()
        await pilot.pause()
        assert panel(app) == ghost.ghost_blink_art("pending")
        assert widget.styles.color == colour
        app.unblink()
        await pilot.pause()
        assert panel(app) == ghost.ghost_art("pending")
        assert widget.styles.color == colour


async def test_a_selection_change_after_blink_shows_the_open_art_of_the_new_status() -> None:
    app, _ = build(rows())
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        app.blink()
        await pilot.pause()
        await pilot.press("down")
        await pilot.pause()
        assert panel(app) == ghost.ghost_art("denied")
        assert app.ghost_text == ghost.ghost_art("denied")


async def test_blink_while_the_ghost_is_hidden_changes_nothing() -> None:
    app, _ = build(rows())
    async with app.run_test(size=(90, 30)) as pilot:
        await pilot.pause()
        assert not app.query_one("#ghost").display
        before = panel(app)
        app.blink()
        await pilot.pause()
        assert panel(app) == before
        assert app.ghost_text == before


async def test_blink_and_unblink_never_call_the_runner_and_the_keys_behave_as_before() -> None:
    app, runner = build(rows())
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        app.blink()
        app.unblink()
        await pilot.pause()
        assert runner.calls == []
        await pilot.press("a", "y")
        assert runner.calls == [("approve", rid(1))]
        await pilot.press("d", "y")
        assert runner.calls[-1] == ("deny", rid(1))
        await pilot.press("r")
        await pilot.press("q")
        await pilot.pause()
    assert not app.is_running


def test_the_timer_defaults_are_5_seconds_and_150_milliseconds() -> None:
    assert hasattr(ConsoleApp, "blink")
    parameters = inspect.signature(ConsoleApp).parameters
    assert parameters["blink_interval"].default == 5.0
    assert parameters["blink_duration"].default == 0.15
