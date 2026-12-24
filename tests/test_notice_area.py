"""The header's notice area, and the one thing that currently raises it.

Syncing takes the later of two edits and keeps the one that lost on the
server. That half was already built and tested. What these cover is the other
half: a student who is never told has no reason to go and look, and a sync
that runs on a timer gives them no moment to be told in.
"""

from __future__ import annotations

from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent

from pulse.data.context import DataContext
from pulse.services.account_service import SyncReport
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.background import Outcome
from pulse.ui.main_window import MainWindow
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.notice_button import Notice, NoticeButton


@pytest.fixture
def window(
    qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(context, settings))
    yield main_window
    main_window.close()
    main_window.setParent(None)
    main_window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


@pytest.fixture
def button(qt_app, settings: SettingsService) -> Iterator[NoticeButton]:
    theme = ThemeManager(qt_app, settings)
    notices = NoticeButton(theme)
    yield notices
    notices.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


# ------------------------------------------------------------- the control


class TestTheControlItself:
    def test_it_is_not_there_when_there_is_nothing_to_say(self, button: NoticeButton):
        """A bell that can never ring is decoration, which is why it was not built."""
        assert button.isVisibleTo(button.parentWidget()) is False
        assert button.notices == ()

    def test_one_notice_shows_the_control_without_a_count(self, button: NoticeButton):
        button.set_notices([Notice(text="A value was replaced.", page="settings")])

        assert button.isHidden() is False
        # "1" beside a single notice is noise.
        assert button.text() == ""
        assert "A value was replaced." in button.toolTip()
        assert button.accessibleName() == "1 notice"

    def test_more_than_one_is_counted(self, button: NoticeButton):
        button.set_notices([Notice(text="One."), Notice(text="Two.")])

        assert button.text() == "2"
        assert button.accessibleName() == "2 notices"
        assert "One." in button.toolTip() and "Two." in button.toolTip()

    def test_a_notice_that_leads_somewhere_says_so(self, button: NoticeButton):
        button.set_notices([Notice(text="Something.", page="settings")])
        assert "Click to see." in button.toolTip()

    def test_a_notice_that_leads_nowhere_does_not_promise_a_click(
        self, button: NoticeButton
    ):
        button.set_notices([Notice(text="Something.")])
        assert "Click to see." not in button.toolTip()

    def test_clicking_hands_over_the_first_notice(self, button: NoticeButton):
        first = Notice(text="One.", page="settings", key="replaced")
        button.set_notices([first, Notice(text="Two.")])
        caught: list[object] = []
        button.activated.connect(caught.append)

        button.click()

        assert caught == [first]

    def test_clicking_with_nothing_to_say_emits_nothing(self, button: NoticeButton):
        caught: list[object] = []
        button.activated.connect(caught.append)
        button.click()
        assert caught == []

    def test_clearing_puts_it_away_again(self, button: NoticeButton):
        button.set_notices([Notice(text="Something.")])
        button.clear()

        assert button.isHidden() is True
        assert button.notices == ()
        assert button.toolTip() == ""

    def test_a_very_long_notice_is_cut_rather_than_filling_the_screen(
        self, button: NoticeButton
    ):
        button.set_notices([Notice(text="word " * 400)])
        assert len(button.toolTip()) <= 400
        assert button.toolTip().endswith("…")


# ------------------------------------------------- what the window does with it


def _finished(window: MainWindow, report: SyncReport) -> None:
    """Deliver a background pass's outcome exactly as the worker would."""
    window._background_finished(Outcome(report=report))  # noqa: SLF001


class TestABackgroundSyncThatReplacedSomething:
    def test_the_window_says_so(self, window: MainWindow):
        _finished(window, SyncReport(sent=1, replaced=1))

        notices = window._header.notice_button  # noqa: SLF001
        assert notices.isHidden() is False
        assert "1 earlier value from another computer was replaced" in notices.toolTip()

    def test_a_sync_that_replaced_nothing_stays_quiet(self, window: MainWindow):
        _finished(window, SyncReport(sent=3, received=2))
        assert window._header.notice_button.isHidden() is True  # noqa: SLF001

    def test_two_passes_add_up_rather_than_the_second_forgetting_the_first(
        self, window: MainWindow
    ):
        """Each answer counts only its own push. The student is owed the total."""
        _finished(window, SyncReport(sent=1, replaced=1))
        _finished(window, SyncReport(sent=1, replaced=2))

        assert "3 earlier values" in window._header.notice_button.toolTip()  # noqa: SLF001

    def test_a_pass_with_no_report_at_all_is_harmless(self, window: MainWindow):
        window._background_finished(Outcome(report=None, error="offline"))  # noqa: SLF001
        assert window._header.notice_button.isHidden() is True  # noqa: SLF001

    def test_reading_it_opens_settings_and_stops_saying_it(self, window: MainWindow):
        _finished(window, SyncReport(sent=1, replaced=1))

        window._open_notice(window._header.notice_button.notices[0])  # noqa: SLF001

        assert window.current_page_key == "settings"
        assert window._header.notice_button.isHidden() is True  # noqa: SLF001

    def test_it_comes_back_if_it_happens_again(self, window: MainWindow):
        _finished(window, SyncReport(sent=1, replaced=1))
        window._open_notice(window._header.notice_button.notices[0])  # noqa: SLF001

        _finished(window, SyncReport(sent=1, replaced=1))

        assert window._header.notice_button.isHidden() is False  # noqa: SLF001
        assert "1 earlier value" in window._header.notice_button.toolTip()  # noqa: SLF001

    def test_signing_out_takes_the_notice_with_it(self, window: MainWindow):
        """Reading the replaced value needs a token, so the notice cannot outlive one."""
        _finished(window, SyncReport(sent=1, replaced=1))
        assert window._header.notice_button.isHidden() is False  # noqa: SLF001

        settings = window.page("settings")
        settings.account_changed.emit()

        assert window._header.notice_button.isHidden() is True  # noqa: SLF001

    def test_the_notice_does_not_repeat_the_directions_it_is(self, window: MainWindow):
        """Clicking goes there, so the notice does not also recite the route."""
        _finished(window, SyncReport(sent=1, replaced=1))
        assert "Settings ->" not in window._header.notice_button.toolTip()  # noqa: SLF001
