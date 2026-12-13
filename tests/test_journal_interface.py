"""The Journal page, driven as the student drives it."""

from __future__ import annotations

from datetime import timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel, QPushButton

from pulse.core.datetime_utils import today as today_date
from pulse.data.context import DataContext
from pulse.data.models import JournalEntry
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.dialogs.journal_dialog import JournalDialog
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.journal_page import JournalPage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.chip import FilterChip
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


def _page(window: MainWindow) -> JournalPage:
    window.navigate("journal")
    page = window._pages["journal"]  # noqa: SLF001
    assert isinstance(page, JournalPage)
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


def _chip(page: JournalPage, value: str) -> FilterChip:
    return next(
        chip for chip in page.findChildren(FilterChip) if chip.value == value
    )


def _write(context: DataContext, **fields) -> JournalEntry:
    defaults = {"entry_date": today_date(), "body": "Short run before school."}
    defaults.update(fields)
    return context.journal.add(JournalEntry(**defaults))


# ------------------------------------------------------------- empty state


def test_an_empty_journal_offers_the_form_and_claims_nothing(
    window: MainWindow,
) -> None:
    page = _page(window)

    assert page.findChildren(EmptyState)
    words = _text_of(page)
    assert "Nothing written yet" in words
    assert "never writes an entry for you" in words


# ------------------------------------------------------------- writing


def test_writing_an_entry_stores_exactly_what_was_typed(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    def fill(dialog: JournalDialog) -> int:
        dialog._title.setText("Hill repeats")  # noqa: SLF001
        dialog._text.setPlainText("Eight reps, legs gone by the sixth.")  # noqa: SLF001
        dialog._tags.setText("hills, hard")  # noqa: SLF001
        dialog._mood.set_current("4")  # noqa: SLF001
        return 1

    monkeypatch.setattr(JournalDialog, "exec", fill)
    page = _page(window)

    _button(page, "Write an entry").click()

    stored = context.journal.list_all()
    assert len(stored) == 1
    assert stored[0].title == "Hill repeats"
    assert stored[0].body == "Eight reps, legs gone by the sixth."
    assert stored[0].tags == ("hard", "hills")
    assert stored[0].mood == 4


def test_a_cancelled_form_writes_nothing(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    monkeypatch.setattr(JournalDialog, "exec", lambda self: 0)
    page = _page(window)

    _button(page, "Write an entry").click()

    assert context.journal.count() == 0


def test_an_entry_shows_its_mood_and_tags(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="Back on track", mood=4, tags=("run", "morning"))
    page = _page(window)

    words = _text_of(page)
    assert "Back on track" in words
    assert "Good" in words
    assert "morning" in words


# -------------------------------------------------------------- editing


def test_editing_keeps_the_entry_and_notes_the_change(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    entry = _write(context, title="Back on track", body="First thoughts.")

    def change(dialog: JournalDialog) -> int:
        dialog._text.setPlainText("Second thoughts.")  # noqa: SLF001
        return 1

    monkeypatch.setattr(JournalDialog, "exec", change)
    page = _page(window)

    _button(page, "Edit").click()

    stored = context.journal.get(entry.id or 0)
    assert stored is not None
    assert stored.body == "Second thoughts."
    assert stored.entry_date == entry.entry_date
    assert stored.was_edited
    assert "edited" in _text_of(page)


def test_marking_a_milestone_is_one_click_and_reversible(
    window: MainWindow, context: DataContext
) -> None:
    entry = _write(context, title="First 10k")
    page = _page(window)

    _button(page, "Mark as milestone").click()
    assert (context.journal.get(entry.id or 0) or entry).is_milestone

    _button(page, "Unmark").click()
    assert not (context.journal.get(entry.id or 0) or entry).is_milestone


def test_deleting_asks_first_and_says_what_goes(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    entry = _write(context, title="Back on track", tags=("run",))
    asked: list[str] = []

    def refuse(_theme, *, title: str, question: str, confirm_text: str = "", parent=None):
        asked.append(question)
        return False

    monkeypatch.setattr("pulse.ui.pages.journal_page.confirm", refuse)
    page = _page(window)

    _button(page, "Delete").click()

    assert asked and "cannot be undone" in asked[0]
    assert context.journal.get(entry.id or 0) is not None


def test_confirming_the_delete_removes_it(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    entry = _write(context, title="Back on track", tags=("run",))
    monkeypatch.setattr(
        "pulse.ui.pages.journal_page.confirm",
        lambda *args, **kwargs: True,
    )
    page = _page(window)

    _button(page, "Delete").click()

    assert context.journal.get(entry.id or 0) is None
    assert context.db.query_all("SELECT * FROM journal_tags") == []


# ------------------------------------------------------------- filtering


def test_a_tag_chip_narrows_the_list_and_clears_again(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="Hill repeats", tags=("hills",))
    _write(context, title="Easy jog", tags=("easy",))
    page = _page(window)

    _chip(page, "hills").click()

    assert "Hill repeats" in _text_of(page)
    assert "Easy jog" not in _text_of(page)

    _button(page, "Clear").click()
    assert "Easy jog" in _text_of(page)


def test_the_milestone_chip_shows_only_milestones(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="First 10k", is_milestone=True)
    _write(context, title="Ordinary Tuesday")
    page = _page(window)

    _chip(page, "milestones").click()

    words = _text_of(page)
    assert "First 10k" in words
    assert "Ordinary Tuesday" not in words


def test_searching_matches_the_writing(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="Hill repeats", body="Up and down eight times.")
    _write(context, title="Rest day", body="Read a book.")
    page = _page(window)

    page._on_search("book")  # noqa: SLF001

    words = _text_of(page)
    assert "Rest day" in words
    assert "Hill repeats" not in words


def test_a_filter_that_matches_nothing_says_how_many_entries_there_are(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="Hill repeats")
    page = _page(window)

    page._on_search("nothing like this")  # noqa: SLF001

    words = _text_of(page)
    assert "Nothing matches those filters" in words
    assert "You have 1 entries" in words


def test_the_period_control_narrows_by_date(
    window: MainWindow, context: DataContext
) -> None:
    _write(context, title="This week")
    _write(context, title="Months ago", entry_date=today_date() - timedelta(days=200))
    page = _page(window)

    page._periods.set_current("30", notify=True)  # noqa: SLF001

    words = _text_of(page)
    assert "This week" in words
    assert "Months ago" not in words


def test_writing_tells_the_rest_of_the_window(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    monkeypatch.setattr(
        JournalDialog,
        "exec",
        lambda dialog: (dialog._text.setPlainText("Something."), 1)[1],  # noqa: SLF001
    )
    page = _page(window)
    heard: list[int] = []
    page.data_changed.connect(lambda: heard.append(1))

    _button(page, "Write an entry").click()

    assert heard == [1]
