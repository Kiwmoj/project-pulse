"""The Study page, driven as the student drives it.

The clock is a real :class:`QTimer`, but :meth:`FocusTimer.tick` is public, so
these tests run an hour forward in a few milliseconds and then check what is
in the database - which is the only thing that outlives the window.
"""

from __future__ import annotations

from datetime import time, timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel, QPushButton

from pulse.core.datetime_utils import today as today_date
from pulse.data.context import DataContext
from pulse.data.models import Assessment, SchoolScheduleEntry
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.services.study_service import BREAK_AFTER_MINUTES, FINISHED, INTERRUPTED, STOPPED
from pulse.ui.main_window import MainWindow
from pulse.ui.dialogs.exam_dialog import ExamDialog
from pulse.ui.pages.study_page import EXAMS_SECTION, FOCUS_SECTION, StudyPage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.exam_tile import ExamTile
from pulse.ui.widgets.focus_timer import BREAK, FOCUS, IDLE, PERSIST_EVERY, FocusTimer


def _destroy(window: MainWindow, qt_app) -> None:
    theme = window._theme  # noqa: SLF001
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


def _window(qt_app, data: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(data, settings))
    window.resize(1440, 900)
    yield window
    _destroy(window, qt_app)


@pytest.fixture
def window(qt_app, context: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    yield from _window(qt_app, context, settings)


def _page(window: MainWindow) -> StudyPage:
    window.navigate("study")
    page = window._pages["study"]  # noqa: SLF001
    assert isinstance(page, StudyPage)
    return page


def _timer(window: MainWindow) -> FocusTimer:
    return _page(window)._timer  # noqa: SLF001


def _run(timer: FocusTimer, seconds: int) -> None:
    for _ in range(seconds):
        timer.tick()


def _text_of(widget) -> str:
    return " ".join(label.text() for label in widget.findChildren(QLabel))


# ------------------------------------------------------------- nothing yet


def test_a_student_who_has_never_studied_is_told_how_it_works(
    window: MainWindow,
) -> None:
    page = _page(window)

    states = [state for state in page.findChildren(EmptyState) if state.isVisibleTo(page)]
    assert states
    words = _text_of(page)
    assert "nothing is rounded up" in words
    assert "earns no points" in words


def test_the_clock_starts_at_the_length_that_is_set(window: MainWindow) -> None:
    timer = _timer(window)

    timer._custom.setValue(40)  # noqa: SLF001

    assert timer.phase == IDLE
    assert timer.remaining == 40 * 60
    assert "40:00" in _text_of(timer)


# ----------------------------------------------------------------- running


def test_starting_the_clock_opens_a_record_at_once(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer._subject.setText("Physics")  # noqa: SLF001

    timer.start_session()

    assert timer.phase == FOCUS
    assert context.focus.count() == 1
    stored = context.focus.list_running()[0]
    assert stored.subject == "Physics"
    assert stored.status == "running"


def test_the_seconds_are_written_down_while_it_runs(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer.start_session()

    _run(timer, PERSIST_EVERY * 4)

    stored = context.focus.list_running()[0]
    assert stored.focus_seconds == PERSIST_EVERY * 4


def test_paused_time_is_not_counted_as_focus(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer.start_session()
    _run(timer, 60)

    timer.pause()
    _run(timer, 600)  # the clock is stopped, so these are not seconds of focus

    assert timer.focus_seconds == 60
    assert context.focus.list_running()[0].focus_seconds == 60
    assert "PAUSED" in _text_of(timer)


def test_resuming_carries_on_from_where_it_stopped(window: MainWindow) -> None:
    timer = _timer(window)
    timer.start_session()
    _run(timer, 60)
    timer.pause()

    timer.resume()
    _run(timer, 30)

    assert timer.focus_seconds == 90
    assert timer.running


def test_the_focus_runs_into_the_break_and_then_closes(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer._custom.setValue(5)  # noqa: SLF001
    timer._break_control.set_current("5", notify=True)  # noqa: SLF001
    timer.start_session()

    _run(timer, 5 * 60)
    assert timer.phase == BREAK

    _run(timer, 5 * 60)

    assert timer.phase == IDLE
    stored = context.focus.list_recent()[0]
    assert stored.status == FINISHED
    assert stored.focus_seconds == 300
    assert stored.break_seconds == 300


def test_with_no_break_set_the_session_closes_when_the_focus_is_up(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer._custom.setValue(5)  # noqa: SLF001
    timer._break_control.set_current("0", notify=True)  # noqa: SLF001
    timer.start_session()

    _run(timer, 5 * 60)

    assert timer.phase == IDLE
    assert context.focus.list_recent()[0].break_seconds == 0


def test_the_note_is_saved_with_the_session_it_belongs_to(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer._custom.setValue(5)  # noqa: SLF001
    timer._break_control.set_current("0", notify=True)  # noqa: SLF001
    timer._notes.setText("Past paper, section B")  # noqa: SLF001
    timer.start_session()

    _run(timer, 5 * 60)

    assert context.focus.list_recent()[0].notes == "Past paper, section B"
    assert timer.notes == ""  # cleared, ready for the next one


def test_ending_early_keeps_the_time_that_ran(
    window: MainWindow, context: DataContext
) -> None:
    timer = _timer(window)
    timer._custom.setValue(50)  # noqa: SLF001
    timer.start_session()
    _run(timer, 7 * 60)

    timer.stop_session()

    stored = context.focus.list_recent()[0]
    assert stored.status == STOPPED
    assert stored.focus_seconds == 420
    assert stored.planned_minutes == 50
    assert timer.phase == IDLE


def test_the_length_cannot_be_changed_while_a_session_runs(
    window: MainWindow,
) -> None:
    timer = _timer(window)
    timer._custom.setValue(25)  # noqa: SLF001
    timer.start_session()

    assert not timer._custom.isEnabled()  # noqa: SLF001
    assert not timer._length.isEnabled()  # noqa: SLF001
    assert timer._subject.isReadOnly()  # noqa: SLF001


# --------------------------------------------------------------- the page


def test_the_page_shows_what_the_day_added_up_to(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    timer = page._timer  # noqa: SLF001
    timer._custom.setValue(5)  # noqa: SLF001
    timer._break_control.set_current("0", notify=True)  # noqa: SLF001
    timer._subject.setText("Maths")  # noqa: SLF001
    timer.start_session()
    _run(timer, 5 * 60)

    words = _text_of(page)
    assert "5 min across 1 session" in words
    assert "Maths" in words


def test_the_clock_keeps_running_when_another_page_is_opened(
    window: MainWindow, context: DataContext
) -> None:
    """A focus session is not interrupted by looking something up."""
    timer = _timer(window)
    timer.start_session()
    _run(timer, 120)

    window.navigate("command_center")
    window.navigate("study")

    assert window._pages["study"]._timer is timer  # noqa: SLF001
    assert timer.phase == FOCUS
    assert timer.focus_seconds == 120


def test_closing_the_window_records_the_session_rather_than_losing_it(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    windows = _window(qt_app, context, settings)
    window = next(windows)
    timer = _timer(window)
    timer._custom.setValue(50)  # noqa: SLF001
    timer.start_session()
    _run(timer, 180)

    for _ in windows:  # closes the window, as the fixture does
        pass

    assert context.focus.list_running() == []
    stored = context.focus.list_recent()[0]
    assert stored.status == STOPPED
    assert stored.focus_seconds == 180


def test_a_session_left_running_is_closed_the_next_time_the_page_opens(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    """The laptop lid closed. The minutes that ran are still on record."""
    service = Services.build(context, settings).study
    stale = service.start(planned_minutes=50, day=today_date())
    service.record(stale.id or 0, focus_seconds=1200)

    windows = _window(qt_app, context, settings)
    window = next(windows)
    try:
        page = _page(window)
        assert page is not None
        closed = context.focus.get(stale.id or 0)
        assert closed is not None
        assert closed.status == INTERRUPTED
        assert closed.focus_minutes == 20
        assert "pulse closed while it ran" in _text_of(page).lower()
    finally:
        for _ in windows:
            pass


def test_the_walk_is_suggested_only_once_the_day_has_earned_it(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    assert "Worth getting up" not in _text_of(page)

    service = Services.build(context, Services.build(context).settings).study
    session = service.start(planned_minutes=60, day=today_date())
    service.finish(session.id or 0, focus_seconds=(BREAK_AFTER_MINUTES + 5) * 60)
    page.reload()

    assert "Worth getting up" in _text_of(page)


def test_the_suggestion_defers_to_the_timetable(
    window: MainWindow, context: DataContext
) -> None:
    day = today_date()
    context.schedule.add(
        SchoolScheduleEntry(
            title="Physics paper 2",
            category="exam",
            day_of_week=day.weekday(),
            start_time=time(0, 1),
            end_time=time(23, 59),
        )
    )
    service = Services.build(context).study
    session = service.start(planned_minutes=60, day=day)
    service.finish(session.id or 0, focus_seconds=(BREAK_AFTER_MINUTES + 5) * 60)

    page = _page(window)

    words = _text_of(page)
    assert "A walk when you are free" in words
    assert "does not interrupt" in words


def test_history_says_plainly_when_a_session_was_cut_short(
    window: MainWindow, context: DataContext
) -> None:
    service = Services.build(context).study
    session = service.start(planned_minutes=50, subject="History", day=today_date())
    service.stop(session.id or 0, focus_seconds=12 * 60)

    page = _page(window)

    assert "12 min of 50 min planned" in _text_of(page)
    assert "stopped early" in _text_of(page)


# ----------------------------------------------------------------- exams


def _exams(window: MainWindow) -> StudyPage:
    page = _page(window)
    page._on_section(EXAMS_SECTION)  # noqa: SLF001
    return page


def _exam_tiles(page: StudyPage) -> list[ExamTile]:
    return [tile for tile in page.findChildren(ExamTile) if tile.isVisibleTo(page)]


def _button(widget, text: str):
    return next(
        button
        for button in widget.findChildren(QPushButton)
        if button.text() == text and button.isVisibleTo(widget)
    )


def _add(context: DataContext, **fields) -> Assessment:
    defaults = {
        "title": "Physics paper 2",
        "subject": "Physics",
        "kind": "exam",
        "due_on": today_date() + timedelta(days=7),
    }
    defaults.update(fields)
    return context.assessments.add(Assessment(**defaults))


def test_the_exams_section_starts_empty_and_says_what_it_would_do(
    window: MainWindow,
) -> None:
    page = _exams(window)

    words = _text_of(page)
    assert "Nothing written down yet" in words
    assert "your timetable is not touched" in words


def test_an_exam_shows_its_countdown_and_its_revision(
    window: MainWindow, context: DataContext
) -> None:
    _add(context, due_on=today_date() + timedelta(days=1), revision_target_minutes=120)
    service = Services.build(context).study
    session = service.start(planned_minutes=60, subject="Physics", day=today_date())
    service.finish(session.id or 0, focus_seconds=3600)

    page = _exams(window)

    tile = _exam_tiles(page)[0]
    assert tile.card.countdown == "Tomorrow"
    assert "1 h of 2 h planned" in _text_of(tile)
    assert tile.meter is not None and tile.meter.fraction == 0.5


def test_adding_an_exam_writes_one_row_and_leaves_the_timetable_alone(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    context.schedule.add(
        SchoolScheduleEntry(
            title="Double maths",
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(10, 30),
        )
    )
    before = [entry.model_dump() for entry in context.schedule.list_all()]

    def fill(dialog: ExamDialog) -> int:
        dialog._title.setText("Chemistry mock")  # noqa: SLF001
        dialog._subject.setCurrentText("Chemistry")  # noqa: SLF001
        dialog._target.setValue(180)  # noqa: SLF001
        return 1

    monkeypatch.setattr(ExamDialog, "exec", fill)
    page = _exams(window)

    _button(page, "Add an exam").click()

    stored = context.assessments.list_all()
    assert [item.title for item in stored] == ["Chemistry mock"]
    assert stored[0].revision_target_minutes == 180
    assert [entry.model_dump() for entry in context.schedule.list_all()] == before


def test_a_cancelled_form_writes_nothing(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    monkeypatch.setattr(ExamDialog, "exec", lambda self: 0)
    page = _exams(window)

    _button(page, "Add an exam").click()

    assert context.assessments.count() == 0


def test_marking_one_done_moves_it_behind_you(
    window: MainWindow, context: DataContext
) -> None:
    assessment = _add(context, due_on=today_date() + timedelta(days=2))
    page = _exams(window)

    _button(_exam_tiles(page)[0], "Mark done").click()

    stored = context.assessments.get(assessment.id or 0)
    assert stored is not None and stored.is_done
    assert "Behind you" in _text_of(page)


def test_removing_an_exam_asks_first(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    assessment = _add(context)
    asked: list[str] = []

    def refuse(_theme, *, title: str, question: str, confirm_text: str = "", parent=None):
        asked.append(question)
        return False

    monkeypatch.setattr("pulse.ui.pages.study_page.confirm", refuse)
    page = _exams(window)

    _button(_exam_tiles(page)[0], "Remove").click()

    assert asked and "cannot be undone" in asked[0]
    assert context.assessments.get(assessment.id or 0) is not None


def test_studying_for_an_exam_fills_the_clock_in_without_starting_it(
    window: MainWindow, context: DataContext
) -> None:
    """Nothing starts by itself - the student still presses the button."""
    _add(context, subject="Physics")
    page = _exams(window)

    _button(_exam_tiles(page)[0], "Study for this").click()

    assert page._timer.subject == "Physics"  # noqa: SLF001
    assert page._timer.phase == IDLE  # noqa: SLF001
    assert page._section == FOCUS_SECTION  # noqa: SLF001


def test_a_heavy_day_is_explained_in_the_numbers_it_was_judged_on(
    window: MainWindow, context: DataContext
) -> None:
    day = today_date() + timedelta(days=3)
    _add(context, title="Physics paper 2", due_on=day, start_time=time(9, 0),
         end_time=time(10, 45))

    page = _exams(window)

    words = _text_of(page)
    assert "The heavy days" in words.replace("THE HEAVY DAYS", "The heavy days")
    assert "exam: Physics paper 2" in words
    assert "resting instead is a perfectly good answer" in words
    assert "does not reorganise your week" in words


def test_the_clock_keeps_running_while_the_exams_section_is_open(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    page._timer.start_session()  # noqa: SLF001
    _run(page._timer, 60)  # noqa: SLF001

    page._on_section(EXAMS_SECTION)  # noqa: SLF001
    _run(page._timer, 60)  # noqa: SLF001

    assert page._timer.focus_seconds == 120  # noqa: SLF001
    assert context.focus.list_running()[0].focus_seconds == 120
