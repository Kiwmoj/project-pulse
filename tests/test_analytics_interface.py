"""The Analytics page: what it draws, and what it refuses to draw."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel

from pulse.core.datetime_utils import today as today_date
from pulse.data.context import DataContext
from pulse.data.models import Activity, FocusSession, JournalEntry
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.analytics_page import (
    JOURNEY,
    MOVEMENT,
    STUDY,
    TRAINING,
    AnalyticsPage,
)
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.charts.progression_line import ProgressionChart
from pulse.ui.widgets.charts.trend_bars import TrendChart
from pulse.ui.widgets.empty_state import EmptyState


@pytest.fixture
def window(qt_app, context: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(context, settings))
    window.resize(1440, 900)
    yield window
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


def _page(window: MainWindow, section: str = MOVEMENT) -> AnalyticsPage:
    window.navigate("analytics")
    page = window._pages["analytics"]  # noqa: SLF001
    assert isinstance(page, AnalyticsPage)
    page._on_section(section)  # noqa: SLF001
    return page


def _text_of(widget) -> str:
    return "\n".join(
        label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)
    )


def _charts(page: AnalyticsPage) -> list[TrendChart]:
    return [chart for chart in page.findChildren(TrendChart) if chart.isVisibleTo(page)]


def _activity(context: DataContext, **fields) -> Activity:
    defaults = {
        "title": "Evening run",
        "activity_type": "run",
        "occurred_on": today_date(),
        "duration_minutes": 40,
    }
    defaults.update(fields)
    return context.activities.add(Activity(**defaults))


# ------------------------------------------------------------ empty states


def test_an_empty_database_charts_nothing_and_says_why(window: MainWindow) -> None:
    page = _page(window)

    assert page.findChildren(EmptyState)
    assert not _charts(page)
    words = _text_of(page)
    assert "Nothing to chart yet" in words
    assert "never estimates a figure to fill a gap" in words


def test_a_section_with_no_records_says_so_rather_than_drawing_an_axis(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    page = _page(window, STUDY)

    assert not _charts(page)
    assert "No focus sessions in this range" in _text_of(page)


# ---------------------------------------------------------------- movement


def test_the_movement_section_charts_what_was_recorded(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, duration_minutes=40, distance_km=6.0)
    _activity(
        context,
        title="Walk home",
        activity_type="walk",
        duration_minutes=20,
        occurred_on=today_date() - timedelta(days=1),
    )

    page = _page(window)

    assert _charts(page)
    words = _text_of(page)
    assert "Activity over time" in words
    assert "1 h" in words
    assert "What the time went on" in words
    assert "67%" in words or "66%" in words


def test_the_distribution_explains_what_the_shares_are_of(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    words = _text_of(_page(window))

    assert "Shares are of recorded minutes in this window" in words
    assert "a type you have not recorded does not appear" in words


def test_the_chart_says_that_empty_periods_are_drawn_empty(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    assert "drawn empty rather than skipped" in _text_of(_page(window))


def test_clicking_a_period_asks_the_shell_to_open_that_day(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)
    page = _page(window)
    heard: list[date] = []
    page.day_selected.connect(lambda day: heard.append(day))

    chart = _charts(page)[0]
    chart.period_selected.emit(chart._series.points[-1])  # noqa: SLF001

    assert heard and isinstance(heard[0], date)


# ---------------------------------------------------------------- training


def test_the_training_section_charts_each_movement_it_has_sets_for(
    window: MainWindow, context: DataContext
) -> None:
    from pulse.data.models import ExerciseSet

    activity = _activity(context, title="Lower body", activity_type="strength")
    squat = context.exercises.ensure("Goblet squat")
    context.exercise_sets.replace_for_activity(
        activity.id or 0,
        [
            ExerciseSet(
                exercise_id=squat.id,
                exercise_name=squat.name,
                position=0,
                reps=8,
                weight_kg=20.0,
            )
        ],
    )

    page = _page(window, TRAINING)

    assert [chart for chart in page.findChildren(ProgressionChart)]
    words = _text_of(page)
    assert "Goblet squat" in words
    assert "Training sessions" in words


# ------------------------------------------------------------------- study


def test_the_study_section_says_focus_time_earns_nothing(
    window: MainWindow, context: DataContext
) -> None:
    day = today_date()
    context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=50,
            focus_seconds=50 * 60,
            status="finished",
        )
    )

    words = _text_of(_page(window, STUDY))

    assert "Focus time" in words
    assert "no study streak" in words
    assert "no target here you can fall behind" in words


# ----------------------------------------------------------------- journey


def test_the_journey_section_lists_milestones_with_their_source(
    window: MainWindow, context: DataContext
) -> None:
    context.journal.add(
        JournalEntry(
            entry_date=today_date(),
            title="First 10k",
            body="Did not stop.",
            is_milestone=True,
        )
    )

    words = _text_of(_page(window, JOURNEY))

    assert "First 10k" in words
    assert "Marked in your journal" in words


def test_the_journey_section_is_honest_when_there_are_none(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    words = _text_of(_page(window, JOURNEY))

    assert "No milestones yet" in words


# ------------------------------------------------------------------ grain


def test_switching_to_months_redraws_from_the_database(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)
    page = _page(window)

    page._grains.set_current("month", notify=True)  # noqa: SLF001

    assert page._overview is not None  # noqa: SLF001
    assert page._overview.grain == "month"  # noqa: SLF001
    assert len(page._overview.movement.points) == 12  # noqa: SLF001
