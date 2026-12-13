"""The Recovery Center, driven as the student drives it.

The form is the whole page: these tests fill it in, press the button and
look at what ended up in the database, then at what the page says back.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel, QPushButton

from pulse.core.datetime_utils import today as today_date
from pulse.data.context import DataContext
from pulse.data.models import CheckIn
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.recovery_page import RecoveryPage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.rating_picker import RatingPicker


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
def window(qt_app, context: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(context, settings))
    window.resize(1440, 900)
    yield window
    _destroy(window, qt_app)


def _page(window: MainWindow) -> RecoveryPage:
    window.navigate("recovery")
    page = window._pages["recovery"]  # noqa: SLF001
    assert isinstance(page, RecoveryPage)
    return page


def _text_of(widget) -> str:
    return "\n".join(
        label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)
    )


def _button(widget, text: str) -> QPushButton:
    return next(
        button
        for button in widget.findChildren(QPushButton)
        if button.text() == text and button.isVisibleTo(widget)
    )


def _picker(page: RecoveryPage, field: str) -> RatingPicker:
    return page._pickers[field]  # noqa: SLF001


def _fill(page: RecoveryPage, **fields) -> None:
    for field, value in fields.items():
        if field == "notes":
            page._notes.setPlainText(value)  # noqa: SLF001
        else:
            _picker(page, field).set_value(value)


# ------------------------------------------------------------------ the form


def test_the_form_asks_four_questions_and_says_they_are_optional(
    window: MainWindow,
) -> None:
    page = _page(window)

    assert len(page.findChildren(RatingPicker)) == 4
    words = _text_of(page)
    assert "Four questions, all optional" in words
    assert "not a medical assessment" in words
    assert "Nothing recorded yet" in words


def test_saving_the_form_writes_what_was_answered(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    _fill(page, energy=2, sleep_quality=3, soreness=4, notes="Legs heavy")

    _button(page, "Save check-in").click()

    stored = context.checkins.get_for_date(today_date())
    assert stored is not None
    assert (stored.energy, stored.sleep_quality, stored.soreness) == (2, 3, 4)
    assert stored.readiness is None
    assert stored.notes == "Legs heavy"


def test_an_empty_form_writes_no_check_in(
    window: MainWindow, context: DataContext
) -> None:
    """Pressing the button without answering must not claim a check-in."""
    page = _page(window)

    _button(page, "Save check-in").click()

    assert context.checkins.count() == 0


def test_todays_answers_come_back_into_the_form(
    window: MainWindow, context: DataContext
) -> None:
    context.checkins.save(
        CheckIn(entry_date=today_date(), energy=4, readiness=5, notes="Good day")
    )
    page = _page(window)

    assert _picker(page, "energy").value == 4
    assert _picker(page, "readiness").value == 5
    assert _picker(page, "soreness").value is None
    assert page._notes.toPlainText() == "Good day"  # noqa: SLF001
    assert _button(page, "Update check-in") is not None


def test_a_second_save_corrects_the_day_rather_than_adding_one(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    _fill(page, energy=2)
    _button(page, "Save check-in").click()

    _fill(page, energy=5)
    _button(page, "Update check-in").click()

    assert context.checkins.count() == 1
    stored = context.checkins.get_for_date(today_date())
    assert stored is not None and stored.energy == 5


def test_a_rating_can_be_taken_back_to_not_said(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    _fill(page, energy=2, soreness=4)
    _button(page, "Save check-in").click()

    _fill(page, soreness=None)
    _button(page, "Update check-in").click()

    stored = context.checkins.get_for_date(today_date())
    assert stored is not None
    assert stored.soreness is None
    assert stored.energy == 2


def test_the_picker_shows_the_word_for_the_rating(window: MainWindow) -> None:
    page = _page(window)
    picker = _picker(page, "soreness")

    picker.set_value(5)

    assert picker._word.text() == "Very sore"  # noqa: SLF001
    picker.set_value(None)
    assert picker._word.text() == "Not said"  # noqa: SLF001


# ------------------------------------------------------------ what it says


def test_what_was_said_is_printed_back_without_a_score(
    window: MainWindow, context: DataContext
) -> None:
    context.checkins.save(
        CheckIn(entry_date=today_date(), energy=2, sleep_quality=2, readiness=3, soreness=4)
    )
    page = _page(window)

    words = _text_of(page)
    assert "What you said about today" in words
    assert "energy low" in words
    assert "Energy 2/5" in words
    assert "%" not in words


def test_a_sore_day_is_answered_with_a_suggestion_that_names_its_reason(
    window: MainWindow, context: DataContext
) -> None:
    context.checkins.save(CheckIn(entry_date=today_date(), soreness=5))
    page = _page(window)

    words = _text_of(page)
    assert "Suggestions, not instructions" in words
    assert "Because you rated soreness 5 of 5." in words
    assert "talk to someone who can look at it" in words


def test_a_good_day_is_not_turned_into_a_push(
    window: MainWindow, context: DataContext
) -> None:
    context.checkins.save(CheckIn(entry_date=today_date(), readiness=5, energy=5, soreness=1))
    page = _page(window)

    words = _text_of(page).lower()
    assert "not a reason to do more than you planned" in words
    assert "push through" not in words


def test_the_history_shows_the_days_that_were_answered(
    window: MainWindow, context: DataContext
) -> None:
    today = today_date()
    context.checkins.save(CheckIn(entry_date=today, energy=3))
    context.checkins.save(
        CheckIn(entry_date=today - timedelta(days=2), energy=5, notes="Felt strong")
    )
    page = _page(window)

    words = _text_of(page)
    assert "2 of the last 14 days" in words
    assert "Felt strong" in words
    assert "Days you did not answer are blank rather than zero" in words


def test_saving_tells_the_rest_of_the_window(
    window: MainWindow, context: DataContext
) -> None:
    page = _page(window)
    heard: list[int] = []
    page.data_changed.connect(lambda: heard.append(1))

    _fill(page, energy=3)
    _button(page, "Save check-in").click()

    assert heard == [1]
