"""The Achievements page, driven as the student sees it.

The page is a reader: it brings the ledger into line with the records and then
prints it. These tests therefore check two things - that opening the page is
enough to make the experience appear, and that every figure on it can be traced
back to a row in the database.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel

from pulse.core.datetime_utils import today as today_date
from pulse.data.context import DataContext
from pulse.data.models import Activity, Workout
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.services.xp_service import HISTORY_DAYS, XP_RULES, XPService
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.achievements_page import AchievementsPage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.progress_meter import ProgressMeter
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile


def _destroy(window: MainWindow, qt_app) -> None:
    theme = window._theme  # noqa: SLF001
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


def seed_sessions(context: DataContext, *, days: int = 10) -> DataContext:
    """A fortnight of ordinary records, enough to pass a level or two."""
    day = today_date()
    plan = context.workouts.add(Workout(name="Full body base", focus="strength"))
    for offset in range(days):
        context.activities.add(
            Activity(
                title=f"Session {offset}",
                activity_type="run" if offset % 2 else "strength",
                occurred_on=day - timedelta(days=offset),
                duration_minutes=45,
                workout_id=plan.id if offset % 2 == 0 else None,
            )
        )
    return context


@pytest.fixture
def recorded(context: DataContext) -> DataContext:
    return seed_sessions(context)


def _window(qt_app, data: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(data, settings))
    window.resize(1440, 900)
    yield window
    _destroy(window, qt_app)


@pytest.fixture
def window(qt_app, recorded: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    yield from _window(qt_app, recorded, settings)


@pytest.fixture
def empty_window(qt_app, context: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    yield from _window(qt_app, context, settings)


def _page(window: MainWindow) -> AchievementsPage:
    window.navigate("achievements")
    page = window._pages["achievements"]  # noqa: SLF001
    assert isinstance(page, AchievementsPage)
    return page


def _text_of(widget) -> str:
    return " ".join(label.text() for label in widget.findChildren(QLabel))


# ----------------------------------------------------------- nothing yet


def test_a_student_with_no_records_is_told_where_experience_comes_from(
    empty_window: MainWindow,
) -> None:
    page = _page(empty_window)

    states = [state for state in page.findChildren(EmptyState) if state.isVisibleTo(page)]
    assert len(states) == 1
    words = _text_of(states[0])
    assert "No experience yet" in words
    assert "nothing to unlock first" in words


def test_the_empty_page_shows_no_level_meter(empty_window: MainWindow) -> None:
    """Nothing earned is said in words, not drawn as an empty bar."""
    page = _page(empty_window)

    assert [m for m in page.findChildren(ProgressMeter) if m.isVisibleTo(page)] == []


# --------------------------------------------------- experience from records


def test_opening_the_page_is_enough_to_earn_the_experience_on_record(
    window: MainWindow, recorded: DataContext
) -> None:
    """The ledger is worked out from the records, so no button is needed.

    These sessions were written straight into the database, the way a
    database recorded before any of this existed would hold them, and not one
    of them went through an "award me" call.
    """
    _page(window)

    assert recorded.xp.total() > 0
    for activity in recorded.activities.list_filtered():
        assert recorded.xp.list_for_source(f"activity:{activity.id}")


def test_the_level_card_reports_the_level_the_ledger_adds_up_to(
    window: MainWindow, recorded: DataContext
) -> None:
    page = _page(window)
    standing = XPService(recorded).standing()

    assert standing.level >= 2
    assert f"Level {standing.level}" in _text_of(page)
    assert standing.title in _text_of(page)


def test_the_meter_shows_how_far_through_the_level_it_is(
    window: MainWindow, recorded: DataContext
) -> None:
    page = _page(window)
    standing = XPService(recorded).standing()

    meter = next(m for m in page.findChildren(ProgressMeter) if m.isVisibleTo(page))
    assert meter.fraction == pytest.approx(standing.fraction, abs=0.01)


def test_the_tiles_report_the_stored_totals(
    window: MainWindow, recorded: DataContext
) -> None:
    page = _page(window)
    tiles = {
        tile.findChildren(QLabel)[0].text(): tile
        for tile in page.findChildren(StatTile)
        if tile.isVisibleTo(page)
    }

    assert str(recorded.xp.total()) in _text_of(tiles["Experience"])
    assert str(recorded.xp.total_on(today_date())) in _text_of(tiles["Today"])


def test_the_history_lists_the_awards_that_were_actually_made(
    window: MainWindow, recorded: DataContext
) -> None:
    page = _page(window)
    words = _text_of(page)

    newest = recorded.xp.list_recent(1)[0]
    assert f"+{newest.points} XP" in words
    assert newest.detail in words


def test_the_fortnight_of_bars_covers_every_day(window: MainWindow) -> None:
    page = _page(window)

    bars = next(b for b in page.findChildren(SparkBars) if b.isVisibleTo(page))
    assert len(bars.values) == HISTORY_DAYS
    assert bars.values[-1][0] == today_date()
    assert bars.peak > 0


def test_the_levels_reached_are_dated(window: MainWindow, recorded: DataContext) -> None:
    page = _page(window)

    milestone = recorded.levels.list_all()[0]
    assert f"Level {milestone.level}" in _text_of(page)
    assert str(milestone.total_xp) in _text_of(page)


def test_every_rule_that_can_pay_out_is_printed(window: MainWindow) -> None:
    """There is no award a student could only find by accident."""
    page = _page(window)
    words = _text_of(page)

    for rule in XP_RULES:
        assert rule.label in words
        assert rule.award in words
        assert rule.description in words


def test_the_daily_cap_is_stated_on_the_page(window: MainWindow) -> None:
    assert "60 XP together at most" in _text_of(_page(window))


# ------------------------------------------------------------ no double pay


def test_reopening_the_page_does_not_award_anything_again(
    window: MainWindow, recorded: DataContext
) -> None:
    _page(window)
    earned = recorded.xp.total()

    window.navigate("command_center")
    _page(window)

    assert recorded.xp.total() == earned


def test_a_session_recorded_elsewhere_shows_up_on_the_next_visit(
    window: MainWindow, recorded: DataContext
) -> None:
    _page(window)
    before = recorded.xp.total()

    recorded.activities.add(
        Activity(
            title="Evening walk",
            activity_type="walk",
            occurred_on=today_date(),
            duration_minutes=40,
        )
    )
    window.navigate("command_center")
    page = _page(window)

    assert recorded.xp.total() > before
    assert "Evening walk" in _text_of(page)


def test_deleting_a_session_takes_its_experience_off_the_page(
    window: MainWindow, recorded: DataContext
) -> None:
    page = _page(window)
    before = recorded.xp.total()
    removed = recorded.activities.list_recent(1)[0]

    recorded.activities.delete(removed.id)
    window.navigate("command_center")
    page = _page(window)

    assert recorded.xp.total() < before
    assert str(recorded.xp.total()) in _text_of(page)
