"""The Analytics page: what it draws, and what it refuses to draw."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox

from pulse.core.datetime_utils import MONTH_NAMES, today as today_date
from pulse.data.context import DataContext
from pulse.data.models import Activity, FocusSession, JournalEntry
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.analytics_page import (
    JOURNEY,
    MOVEMENT,
    RECORDS,
    REPORT,
    STUDY,
    TRAINING,
    AnalyticsPage,
)
from pulse.ui.export.report_pdf import report_html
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


def test_the_journey_lists_what_happened_with_the_month_it_happened_in(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, title="Morning run")
    context.journal.add(
        JournalEntry(
            entry_date=today_date(),
            title="First 10k",
            body="Did not stop.",
            is_milestone=True,
        )
    )

    page = _page(window, JOURNEY)
    words = _text_of(page)

    assert "Morning run" in words
    assert "First 10k" in words
    assert "Marked as a milestone" in words
    assert MONTH_NAMES[today_date().month - 1] in words


def test_the_journey_says_filtering_changes_the_list_and_not_a_figure(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    assert "never what a figure says" in _text_of(_page(window, JOURNEY))


def test_a_category_chip_narrows_the_journey_without_changing_the_counts(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, title="Morning run")
    day = today_date()
    context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=25,
            focus_seconds=25 * 60,
            subject="Physics",
            status="finished",
        )
    )
    page = _page(window, JOURNEY)

    page._toggle_kind("study")  # noqa: SLF001
    words = _text_of(page)

    assert "Physics" in words
    assert "Morning run" not in words
    assert page._journey is not None  # noqa: SLF001
    assert page._journey.total_events == 2  # noqa: SLF001


def test_filters_that_match_nothing_say_so_and_offer_a_way_back(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)
    page = _page(window, JOURNEY)

    page._toggle_kind("quest")  # noqa: SLF001

    assert "Nothing matches those filters" in _text_of(page)

    page._clear_kinds()  # noqa: SLF001

    assert "Evening run" in _text_of(page)


def test_the_journey_is_honest_when_nothing_has_happened_yet(
    window: MainWindow,
) -> None:
    assert "Nothing to show yet" in _text_of(_page(window, JOURNEY))


# ----------------------------------------------------------------- records


def test_the_records_section_prints_personal_bests_with_their_day(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, title="Long run", duration_minutes=75, distance_km=10.4)

    words = _text_of(_page(window, RECORDS))

    assert "Longest session" in words
    assert "1 h 15 min" in words
    assert "10.4 km" in words


def test_the_records_section_says_whose_history_it_is_measuring_against(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    words = _text_of(_page(window, RECORDS))

    assert "does not rank you against other people" in words
    assert "not as a bar you have to clear again" in words


def test_the_records_section_is_honest_when_there_are_none(
    window: MainWindow,
) -> None:
    assert "No records yet" in _text_of(_page(window, RECORDS))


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


# ------------------------------------------------------------------ report


def test_the_report_section_prints_the_week_from_the_records(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, title="Morning run", duration_minutes=40)

    words = _text_of(_page(window, REPORT))

    assert "Week of" in words
    assert "1 activity" in words
    assert "Day by day" in words
    assert "Your own highlights" in words


def test_the_report_says_which_sections_hold_nothing(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    words = _text_of(_page(window, REPORT))

    assert "No quests were completed this week." in words
    assert "Pulse does not write a highlight for you." in words


def test_the_report_says_the_week_is_not_over_yet(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context)

    assert "This week is not over" in _text_of(_page(window, REPORT))


def test_the_report_exports_the_week_the_page_is_showing(
    window: MainWindow, context: DataContext, tmp_path, monkeypatch
) -> None:
    _activity(context, title="Morning run")
    page = _page(window, REPORT)
    target = tmp_path / "week.csv"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)

    page._export_csv()  # noqa: SLF001

    text = target.read_text(encoding="utf-8")
    assert "PULSE weekly report" in text
    assert "Activity,Activities completed,1," in text


def test_the_report_exports_a_pdf_that_is_a_pdf(
    window: MainWindow, context: DataContext, tmp_path, monkeypatch
) -> None:
    _activity(context)
    page = _page(window, REPORT)
    target = tmp_path / "week.pdf"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)

    page._export_pdf()  # noqa: SLF001

    assert target.read_bytes()[:5] == b"%PDF-"


def test_cancelling_the_save_dialog_writes_nothing(
    window: MainWindow, context: DataContext, tmp_path, monkeypatch
) -> None:
    _activity(context)
    page = _page(window, REPORT)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: ("", ""))

    page._export_csv()  # noqa: SLF001

    assert list(tmp_path.iterdir()) == []


def test_the_pdf_repeats_what_the_page_says_and_claims_nothing_more(
    window: MainWindow, context: DataContext
) -> None:
    _activity(context, title="Morning run")
    page = _page(window, REPORT)

    html = report_html(page._report)  # noqa: SLF001

    assert "Morning run" in html
    assert "Every figure is a count of what was recorded; nothing is estimated." in html
