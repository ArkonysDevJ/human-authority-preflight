"""N1: the ghost panel of the console (decoration only), with Pilot and fakes."""

from textual.widgets import DataTable, Static

from tests.unit.test_console_app import app_for, make, rid


def visible(app: object, selector: str) -> bool:
    assert list(app.query(selector)), selector  # type: ignore[attr-defined]
    widget = app.query_one(selector)  # type: ignore[attr-defined]
    screen = app.screen.region  # type: ignore[attr-defined]
    region = widget.region
    return bool(
        widget.display
        and region.height > 0
        and region.width > 0
        and region.y + region.height <= screen.height
        and region.x + region.width <= screen.width
    )


def rows() -> list:
    return [make(1, "pending", age=10), make(2, "denied", age=20), make(3, "executed", age=30)]


async def test_at_160x40_the_ghost_is_present_and_table_detail_and_help_are_visible() -> None:
    app, _, _ = app_for(rows())
    async with app.run_test(size=(160, 40)):
        ghosts = list(app.query("#ghost"))
        assert len(ghosts) == 1
        for selector in ("#requests", "#detail", "#help"):
            assert visible(app, selector), selector


async def test_at_120x30_the_table_keeps_at_least_six_visible_rows() -> None:
    app, _, _ = app_for(rows())
    async with app.run_test(size=(120, 30)):
        assert len(list(app.query("#ghost"))) == 1
        table = app.query_one(DataTable)
        assert table.size.height - 1 >= 6  # minus the header row
        for selector in ("#requests", "#detail", "#help"):
            assert visible(app, selector), selector


async def test_at_90x30_the_ghost_is_gone_and_table_detail_and_help_are_visible() -> None:
    app, _, _ = app_for(rows())
    async with app.run_test(size=(90, 30)):
        ghost = list(app.query("#ghost"))
        assert len(ghost) == 1 and not ghost[0].display
        for selector in ("#requests", "#detail", "#help"):
            assert visible(app, selector), selector


async def test_the_ghost_follows_the_terminal_width() -> None:
    app, _, _ = app_for(rows())
    async with app.run_test(size=(160, 40)) as pilot:
        assert len(list(app.query("#ghost"))) == 1
        assert app.query_one("#ghost").display
        await pilot.resize_terminal(90, 30)
        await pilot.pause()
        assert not app.query_one("#ghost").display
        await pilot.resize_terminal(130, 30)
        await pilot.pause()
        assert app.query_one("#ghost").display


async def test_the_ghost_expression_follows_the_selected_status() -> None:
    texts = {}
    for status in ("pending", "approved", "denied", "expired"):
        app, _, _ = app_for([make(1, status, age=10)])
        async with app.run_test(size=(140, 40)):
            texts[status] = getattr(app, "ghost_text", "")
    assert all(texts.values())
    assert len(set(texts.values())) == 4


async def test_the_ghost_does_not_take_the_keys() -> None:
    app, runner, _ = app_for(rows())
    async with app.run_test(size=(160, 40)) as pilot:
        assert len(list(app.query("#ghost"))) == 1
        assert not app.query_one("#ghost", Static).can_focus
        await pilot.press("a", "y")
        assert runner.calls == [("approve", rid(1))]
