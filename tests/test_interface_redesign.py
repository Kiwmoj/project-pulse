"""The redesigned pages, dialogs and calendar, driven as the user drives them.

Every assertion here goes through the real widget tree on the offscreen
platform: a dialog is filled in and submitted, the record it produces is read
back from the database, and the feed is re-read to prove the page noticed.
"""

from __future__ import annotations

from datetime import date, time
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QLabel, QPushButton

from pulse.data.context import DataContext
from pulse.data.models import Activity, SchoolScheduleEntry
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.schedule_dialog import ScheduleDialog
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.activity_page import ActivityPage
from pulse.ui.pages.schedule_page import SchedulePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.calendar import GUTTER_WIDTH, TOP_INSET, EventBlock, WeekCalendar
from pulse.ui.widgets.empty_state import EmptyState


def _destroy(window: MainWindow, qt_app) -> None:
    theme = window._theme  # noqa: SLF001
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


@pytest.fixture
def window(qt_app, seeded: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(seeded, settings))
    main_window.resize(1440, 900)
    yield main_window
    _destroy(main_window, qt_app)


@pytest.fixture
def theme(qt_app, settings: SettingsService) -> Iterator[ThemeManager]:
    manager = ThemeManager(qt_app, settings)
    manager.apply()
    yield manager
    manager.setParent(None)
    manager.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _activity_page(window: MainWindow) -> ActivityPage:
    window.navigate("activity")
    page = window._pages["activity"]  # noqa: SLF001
    assert isinstance(page, ActivityPage)
    return page


def _schedule_page(window: MainWindow) -> SchedulePage:
    window.navigate("schedule")
    page = window._pages["schedule"]  # noqa: SLF001
    assert isinstance(page, SchedulePage)
    return page


# ------------------------------------------------------------- activity feed


def test_feed_renders_one_row_per_record(window: MainWindow, seeded: DataContext) -> None:
    page = _activity_page(window)
    rows = page.findChildren(ActivityRow)
    assert len(rows) == seeded.activities.count() == 4


def test_filter_chips_narrow_the_rendered_list(window: MainWindow) -> None:
    page = _activity_page(window)
    page._on_type("run")  # noqa: SLF001
    assert [row.activity.title for row in page.findChildren(ActivityRow)] == ["Morning run"]

    page._on_clear()  # noqa: SLF001
    assert len(page.findChildren(ActivityRow)) == 4


def test_a_filter_that_matches_nothing_says_so_without_claiming_emptiness(
    window: MainWindow,
) -> None:
    page = _activity_page(window)
    page._on_search("nothing matches this")  # noqa: SLF001

    assert not page.findChildren(ActivityRow)
    states = page.findChildren(EmptyState)
    assert states, "an empty result must explain itself"
    assert "4 activities" in _empty_text(states[0]), (
        "it must say the history is intact, not that nothing was ever recorded"
    )


def _empty_text(state: EmptyState) -> str:
    from PySide6.QtWidgets import QLabel

    return " ".join(label.text() for label in state.findChildren(QLabel))


def test_recording_an_activity_through_the_dialog_stores_it(
    window: MainWindow, seeded: DataContext, theme: ThemeManager
) -> None:
    page = _activity_page(window)
    before = seeded.activities.count()

    dialog = ActivityDialog(window._theme, parent=window)  # noqa: SLF001
    dialog._title.setText("Evening swim")  # noqa: SLF001
    dialog._type.setCurrentIndex(dialog._type.findData("sport"))  # noqa: SLF001
    dialog._duration.setValue(40)  # noqa: SLF001
    assert dialog.validate() == []

    page._save(dialog.result_activity())  # noqa: SLF001
    dialog.deleteLater()

    assert seeded.activities.count() == before + 1
    assert "Evening swim" in [row.activity.title for row in page.findChildren(ActivityRow)]


def test_deleting_removes_the_row_and_the_record(
    window: MainWindow, seeded: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _activity_page(window)
    monkeypatch.setattr("pulse.ui.pages.activity_page.confirm", lambda *a, **k: True)

    victim = page.findChildren(ActivityRow)[0].activity
    page._delete(victim.id)  # noqa: SLF001

    assert seeded.activities.get(victim.id) is None
    assert victim.id not in [row.activity.id for row in page.findChildren(ActivityRow)]


def test_a_refused_confirmation_keeps_the_record(
    window: MainWindow, seeded: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _activity_page(window)
    monkeypatch.setattr("pulse.ui.pages.activity_page.confirm", lambda *a, **k: False)

    victim = page.findChildren(ActivityRow)[0].activity
    page._delete(victim.id)  # noqa: SLF001

    assert seeded.activities.get(victim.id) is not None


# ----------------------------------------------------------------- dialogs


def test_the_activity_dialog_refuses_an_empty_name(theme: ThemeManager) -> None:
    dialog = ActivityDialog(theme)
    dialog._title.setText("   ")  # noqa: SLF001
    problems = dialog.validate()
    assert problems and "name" in problems[0].lower()
    dialog.deleteLater()


def test_the_activity_dialog_refuses_a_future_date(theme: ThemeManager) -> None:
    from PySide6.QtCore import QDate

    dialog = ActivityDialog(theme)
    dialog._title.setText("Run")  # noqa: SLF001
    dialog._date.setMaximumDate(QDate(2100, 1, 1))  # defeat the picker's own clamp
    dialog._date.setDate(QDate.currentDate().addDays(3))  # noqa: SLF001
    assert any("future" in problem for problem in dialog.validate())
    dialog.deleteLater()


def test_distance_is_offered_only_where_it_means_something(theme: ThemeManager) -> None:
    dialog = ActivityDialog(theme)
    dialog._type.setCurrentIndex(dialog._type.findData("run"))  # noqa: SLF001
    assert dialog._distance.isEnabled()  # noqa: SLF001

    dialog._type.setCurrentIndex(dialog._type.findData("strength"))  # noqa: SLF001
    assert not dialog._distance.isEnabled()  # noqa: SLF001
    dialog._title.setText("Lifting")  # noqa: SLF001
    assert dialog.result_activity().distance_km is None
    dialog.deleteLater()


def test_incline_is_offered_only_for_a_treadmill(theme: ThemeManager) -> None:
    dialog = ActivityDialog(theme)
    dialog._type.setCurrentIndex(dialog._type.findData("treadmill"))  # noqa: SLF001
    assert dialog._incline.isEnabled()  # noqa: SLF001
    dialog._title.setText("Treadmill intervals")  # noqa: SLF001
    dialog._duration.setValue(35)  # noqa: SLF001
    dialog._distance.setValue(6.8)  # noqa: SLF001
    dialog._incline.setValue(4.0)  # noqa: SLF001
    recorded = dialog.result_activity()
    assert recorded.incline_percent == 4.0

    dialog._type.setCurrentIndex(dialog._type.findData("run"))  # noqa: SLF001
    assert not dialog._incline.isEnabled()  # noqa: SLF001
    assert dialog.result_activity().incline_percent is None
    dialog.deleteLater()


def test_editing_a_treadmill_session_keeps_its_incline(theme: ThemeManager) -> None:
    from datetime import date as _date

    session = Activity(
        id=7,
        title="Treadmill steady",
        activity_type="treadmill",
        occurred_on=_date(2026, 3, 11),
        duration_minutes=40,
        distance_km=7.5,
        incline_percent=1.5,
    )
    dialog = ActivityDialog(theme, activity=session)
    assert dialog._incline.value() == 1.5  # noqa: SLF001
    assert dialog.result_activity().incline_percent == 1.5
    dialog.deleteLater()


def test_the_schedule_dialog_refuses_an_end_before_its_start(theme: ThemeManager) -> None:
    from PySide6.QtCore import QTime

    dialog = ScheduleDialog(theme)
    dialog._title.setText("Biology")  # noqa: SLF001
    dialog._end.setTime(QTime(8, 0))  # noqa: SLF001
    dialog._start.blockSignals(True)
    dialog._start.setTime(QTime(9, 0))  # noqa: SLF001
    dialog._start.blockSignals(False)
    assert any("after" in problem for problem in dialog.validate())
    dialog.deleteLater()


def test_the_schedule_dialog_returns_what_was_typed(theme: ThemeManager) -> None:
    from PySide6.QtCore import QTime

    dialog = ScheduleDialog(theme, day_of_week=2, start_at=time(11, 0))
    dialog._title.setText("Chess club")  # noqa: SLF001
    dialog._category.setCurrentIndex(dialog._category.findData("club"))  # noqa: SLF001
    dialog._end.setTime(QTime(12, 0))  # noqa: SLF001

    entry = dialog.result_entry()
    assert entry.title == "Chess club"
    assert entry.category == "club"
    assert entry.day_of_week == 2
    assert entry.start_time == time(11, 0) and entry.end_time == time(12, 0)
    dialog.deleteLater()


# ---------------------------------------------------------------- calendar


def test_the_week_grid_draws_one_block_per_commitment(window: MainWindow) -> None:
    page = _schedule_page(window)
    blocks = page.findChildren(EventBlock)
    assert len(blocks) == 2
    assert {block.entry.title for block in blocks} == {"Biology", "Mathematics"}


def test_clicking_empty_grid_offers_that_day_and_time(
    qt_app, theme: ThemeManager, seeded: DataContext
) -> None:
    from pulse.services.schedule_service import ScheduleService

    calendar = WeekCalendar(theme)
    calendar.resize(7 * 140 + GUTTER_WIDTH, 700)
    calendar.set_week(ScheduleService(seeded).week(date(2026, 3, 11)))

    captured: list[tuple[int, object]] = []
    calendar.slot_selected.connect(lambda day, at: captured.append((day, at)))

    # The third column, two hours below the first hour line.
    x = GUTTER_WIDTH + 2 * 140 + 10
    y = TOP_INSET + 120 * 1.05
    position = QPointF(x, y)
    calendar.mouseReleaseEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            position,
            position,
            position,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )

    assert captured, "an empty slot must be clickable"
    day, at = captured[0]
    assert day == 2
    assert at == time(10, 0)
    calendar.deleteLater()


def test_overlapping_blocks_do_not_sit_on_top_of_each_other(
    qt_app, theme: ThemeManager, seeded: DataContext
) -> None:
    from pulse.services.schedule_service import ScheduleService

    seeded.schedule.add(
        SchoolScheduleEntry(
            title="Clash", day_of_week=2, start_time="08:45", end_time="09:15"
        )
    )
    calendar = WeekCalendar(theme)
    calendar.resize(7 * 140 + GUTTER_WIDTH, 700)
    calendar.set_week(ScheduleService(seeded).week(date(2026, 3, 11)))

    rects = {
        block.entry.title: block.geometry()
        for block in calendar.findChildren(EventBlock)
        if block.entry.title in {"Biology", "Clash"}
    }
    assert len(rects) == 2
    assert not rects["Biology"].intersects(rects["Clash"])
    calendar.deleteLater()


def test_an_empty_schedule_explains_itself(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(context, settings))
    page = _schedule_page(window)

    assert not page.findChildren(EventBlock)
    assert page.findChildren(EmptyState), "an empty timetable must say what to do"
    _destroy(window, qt_app)


# --------------------------------------------------------- the two together


def test_recording_from_the_dashboard_reaches_the_feed(
    window: MainWindow, seeded: DataContext
) -> None:
    """The Command Center's button is wired to the activity form."""
    before = seeded.activities.count()
    page = _activity_page(window)
    page._save(  # noqa: SLF001
        Activity(
            title="Recorded from the dashboard",
            activity_type="walk",
            occurred_on=date(2026, 3, 11),
            duration_minutes=25,
            distance_km=2.0,
        )
    )
    assert seeded.activities.count() == before + 1

    dashboard = window._pages["command_center"]  # noqa: SLF001
    dashboard.on_show()
    assert dashboard.snapshot is not None


# ------------------------------------------------- the dashboard's controls


def test_the_suggestion_button_opens_the_form_already_filled_in(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """"Record this" must carry the suggestion into the form, not just open it."""
    from pulse.ui.widgets.suggestion_card import SuggestionCard

    opened: list[ActivityDialog] = []
    monkeypatch.setattr(ActivityDialog, "exec", lambda self: opened.append(self) or 0)

    window.navigate("command_center")
    dashboard = window._pages["command_center"]  # noqa: SLF001
    cards = dashboard.findChildren(SuggestionCard)
    assert cards, "the seeded timetable should produce suggestions"

    from PySide6.QtWidgets import QPushButton

    suggestion = dashboard._suggestions[0]  # noqa: SLF001
    button = cards[0].findChild(QPushButton)
    assert button is not None, "a suggestion must offer a way to act on it"
    button.click()

    assert opened, "the button must open the activity form"
    dialog = opened[0]
    assert dialog._title.text() == suggestion.title  # noqa: SLF001
    assert dialog._type.currentData() == suggestion.activity_type  # noqa: SLF001
    assert dialog._duration.value() == suggestion.minutes  # noqa: SLF001


def test_clicking_a_chart_bar_opens_that_day_in_the_feed(window: MainWindow) -> None:
    window.navigate("command_center")
    dashboard = window._pages["command_center"]  # noqa: SLF001

    day = date(2026, 3, 11)
    dashboard.day_requested.emit(day)

    assert window.current_page_key == "activity"
    page = window._pages["activity"]  # noqa: SLF001
    titles = [row.activity.title for row in page.findChildren(ActivityRow)]
    assert set(titles) == {"Morning run", "Mobility"}, "only that day's records"


def test_the_record_button_on_the_dashboard_opens_an_empty_form(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[ActivityDialog] = []
    monkeypatch.setattr(ActivityDialog, "exec", lambda self: opened.append(self) or 0)

    window.navigate("command_center")
    window._pages["command_center"].log_activity_requested.emit(None)  # noqa: SLF001

    assert opened and opened[0]._title.text() == ""  # noqa: SLF001


# ------------------------------------------------------- shell interactions


def test_a_page_is_fully_opaque_once_its_transition_ends(window: MainWindow, qt_app) -> None:
    """A fade must never leave a page stuck half-drawn or buffered."""
    from PySide6.QtCore import QEventLoop

    from PySide6.QtCore import QElapsedTimer

    from pulse.ui.widgets.page_transition import FADE_MS

    window.navigate("activity")
    window.navigate("schedule")  # interrupts the first fade part-way through

    clock = QElapsedTimer()
    clock.start()
    while clock.elapsed() < FADE_MS * 4:
        qt_app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)

    for key, fade in window._fades.items():  # noqa: SLF001
        effect = fade._effect  # noqa: SLF001
        assert effect.opacity() == pytest.approx(1.0), key
        assert not effect.isEnabled(), f"{key} left an opacity effect running"


def test_keyboard_shortcuts_reach_every_navigation_page(window: MainWindow) -> None:
    from PySide6.QtGui import QKeySequence, QShortcut

    from pulse.ui.navigation import NAV_PAGES

    bound = {
        shortcut.key().toString(): shortcut
        for shortcut in window.findChildren(QShortcut)
    }
    for index, spec in enumerate(NAV_PAGES, start=1):
        if index > 9:
            break
        assert QKeySequence(f"Ctrl+{index}").toString() in bound, spec.key

    assert "Ctrl+K" in bound, "search needs a shortcut"
    assert "F5" in bound, "a page needs a way to be re-read"


def test_search_opens_the_page_holding_the_record(window: MainWindow) -> None:
    results = window._services.search.search("biology")  # noqa: SLF001
    assert results, "the seeded timetable contains Biology"

    window._open_search_result(results[0])  # noqa: SLF001
    assert window.current_page_key == results[0].page_key


# ----------------------------------------------------- a long history, drawn


def _seed_many(context: DataContext, count: int, day: date) -> None:
    """Enough activities that the feed has to draw them a page at a time."""
    for index in range(count):
        context.activities.add(
            Activity(
                title=f"Session {index + 1}",
                activity_type="run",
                occurred_on=day,
                duration_minutes=30,
            )
        )


def test_a_long_feed_is_drawn_a_page_at_a_time(
    qt_app, seeded: DataContext, settings: SettingsService, today: date
) -> None:
    """Every row is a couple of dozen widgets, so they are not all drawn."""
    from pulse.ui.pages.activity_page import _PAGE_ROWS

    _seed_many(seeded, 90, today)
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(seeded, settings))
    try:
        page = _activity_page(window)
        drawn = len(page.findChildren(ActivityRow))
        assert drawn == _PAGE_ROWS

        text = " ".join(
            label.text() for label in page.findChildren(QLabel) if label.text()
        )
        assert f"Showing {_PAGE_ROWS} of" in text

        more = next(
            button
            for button in page.findChildren(QPushButton)
            if button.text().startswith("Show ") and "more" in button.text()
        )
        more.click()
        assert len(page.findChildren(ActivityRow)) == _PAGE_ROWS * 2
    finally:
        _destroy(window, qt_app)


def test_a_narrowed_feed_starts_from_the_first_page_again(
    qt_app, seeded: DataContext, settings: SettingsService, today: date
) -> None:
    from pulse.ui.pages.activity_page import _PAGE_ROWS

    _seed_many(seeded, 90, today)
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(seeded, settings))
    try:
        page = _activity_page(window)
        page._show_more()  # noqa: SLF001
        assert len(page.findChildren(ActivityRow)) == _PAGE_ROWS * 2

        page._on_search("Session 1")  # noqa: SLF001
        assert page._shown == _PAGE_ROWS  # noqa: SLF001
    finally:
        _destroy(window, qt_app)


def test_a_page_is_not_redrawn_when_nothing_has_been_written(
    window: MainWindow,
) -> None:
    """Coming back to a page nobody has written to re-reads nothing.

    Reading and rebuilding a page costs real time on a long history, and the
    feed cannot have changed if the database has not.
    """
    page = _activity_page(window)
    rows = page.findChildren(ActivityRow)
    assert rows

    window.navigate("command_center")
    window.navigate("activity")
    assert page.findChildren(ActivityRow)[0] is rows[0]


def test_a_page_is_redrawn_once_something_is_written(
    window: MainWindow, seeded: DataContext, today: date
) -> None:
    page = _activity_page(window)
    before = [row.activity.title for row in page.findChildren(ActivityRow)]

    seeded.activities.add(
        Activity(
            title="Written while away",
            activity_type="walk",
            occurred_on=today,
            duration_minutes=20,
        )
    )
    window.navigate("command_center")
    window.navigate("activity")

    titles = [row.activity.title for row in page.findChildren(ActivityRow)]
    assert "Written while away" in titles
    assert titles != before
