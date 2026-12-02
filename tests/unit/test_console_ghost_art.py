"""N1: the Braille ghost: exact drawings, colours and the panel colour (decoration only)."""

import re

import pytest
from textual.color import Color

import hap.console.ghost as ghost
from tests.unit.test_console_app import app_for, make

STATUSES = ("idle", "pending", "approved", "executed", "denied", "expired", "failed")

# The Annex of the work order, written out literally (not computed from the constants).
EXPECTED = {
    "idle": "\n".join(
        (
            "⠀⠀⠀⠀⠀⢀⢴⣽⣯⡦⡀⠀⠀⠀⠀⠀",
            "⠀⠀⠀⢀⢴⠽⠟⠛⠛⠻⠯⡦⡀⠀⠀⠀",
            "⠀⢀⢽⡇⣠⠤⣄⠀⠀⣠⠤⣄⢸⡯⡀⠀",
            "⢀⢵⢿⡇⠙⠛⠋⠀⠀⠙⠛⠋⢸⡿⡮⡀",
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
            "⠀⢠⣿⡇⣴⠶⣦⠀⠀⣴⠶⣦⢸⣿⡄⠀",
            "⢠⣿⣿⡇⠻⠶⠟⠀⠀⠻⠶⠟⢸⣿⣿⡄",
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
            "⠀⢀⢽⡇⣠⠤⣄⠀⠀⣠⠤⣄⢸⡯⡀⠀",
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
            "⢀⢕⢕⠅⠙⠛⠋⠀⠀⠙⠛⠋⠨⡪⡪⡀",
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
            "⠀⢠⣿⡇⣤⣤⣤⠄⠠⣤⣤⣤⢸⣿⡄⠀",
            "⢠⣽⣿⡇⠀⠉⠁⠀⠀⠈⠉⠀⢸⣿⣯⡄",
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
            "⠀⢠⣚⡇⡔⣒⢢⠀⠀⣀⣀⡀⢘⣟⡀⠀",
            "⢠⢭⣭⡅⠣⠥⠜⠀⠀⠐⠦⠒⢨⣭⣤⠄",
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


@pytest.mark.parametrize("status", STATUSES)
def test_ghost_art_is_the_annex_drawing_plus_caption(status: str) -> None:
    assert ghost.ghost_art(status) == EXPECTED[status]


@pytest.mark.parametrize("status", STATUSES)
def test_every_drawing_has_nine_rows_of_at_most_16_braille_characters(status: str) -> None:
    need("ART")
    rows = ghost.ART[status]
    assert len(rows) == 9
    for row in rows:
        assert len(row) <= 16
        assert all("\u2800" <= ch <= "\u28ff" for ch in row), row


def test_unknown_status_and_none_give_idle() -> None:
    need("ghost_color")
    assert ghost.ghost_art(None) == ghost.ghost_art("idle")
    assert ghost.ghost_art("unknown") == ghost.ghost_art("idle")
    assert ghost.ghost_color(None) == ghost.ghost_color("idle")
    assert ghost.ghost_color("unknown") == ghost.ghost_color("idle")


def test_colours_are_distinct_rrggbb_strings() -> None:
    need("COLOR", "ghost_color")
    colours = [ghost.ghost_color(s) for s in STATUSES]
    assert all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in colours), colours
    assert len(set(colours)) == 7
    assert set(ghost.COLOR) == set(STATUSES)


@pytest.mark.parametrize("status", ["pending", "approved", "denied", "expired"])
async def test_the_ghost_widget_takes_the_colour_of_the_status(status: str) -> None:
    need("ghost_color")
    app, _, _ = app_for([make(1, status, age=10)])
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        widget = app.query_one("#ghost")
        assert widget.styles.color == Color.parse(ghost.ghost_color(status))
