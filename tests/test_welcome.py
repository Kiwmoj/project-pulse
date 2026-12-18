"""The account offer at start-up, and the promise that it is not a gate.

PULSE is complete without an account. The welcome screen exists so the option
is findable, not so it is unavoidable, and these tests are mostly about the
difference.
"""

from __future__ import annotations

import pytest

from pulse.data.context import DataContext
from pulse.services.settings_service import SettingKeys, SettingsService
from pulse.ui.dialogs.welcome_dialog import CREATE, SIGN_IN, WITHOUT, WelcomeDialog
from pulse.ui.theme.theme_manager import ThemeManager


@pytest.fixture
def theme(qt_app, settings: SettingsService) -> ThemeManager:
    manager = ThemeManager(qt_app, settings)
    manager.apply()
    return manager


class TestItIsNotAGate:
    def test_continuing_without_an_account_is_a_button_of_its_own(self, theme):
        from PySide6.QtWidgets import QPushButton

        dialog = WelcomeDialog(theme)
        labels = [
            b.text() for b in dialog._footer.findChildren(QPushButton)  # noqa: SLF001
            if not b.isHidden()
        ]
        assert "Continue without an account" in labels

    def test_it_is_not_hidden_behind_small_print(self, theme):
        """Three choices, three buttons, equal weight."""
        from PySide6.QtWidgets import QPushButton

        dialog = WelcomeDialog(theme)
        visible = [
            b for b in dialog._footer.findChildren(QPushButton)  # noqa: SLF001
            if not b.isHidden()
        ]
        assert len(visible) == 3
        styles = {b.objectName() for b in visible if b.text() != "Create an account"}
        assert styles == {"GhostButton"}, "the other two should match each other"

    def test_closing_it_means_without_an_account(self, theme):
        dialog = WelcomeDialog(theme)
        dialog.reject()
        assert dialog.choice == WITHOUT

    def test_the_default_before_anything_is_pressed_is_without(self, theme):
        assert WelcomeDialog(theme).choice == WITHOUT

    def test_there_is_no_duplicate_cancel(self, theme):
        """"Continue without an account" already is the cancel button."""
        dialog = WelcomeDialog(theme)
        assert dialog._cancel.isHidden()  # noqa: SLF001

    def test_other_dialogs_keep_their_cancel(self, theme):
        from pulse.ui.dialogs.activity_dialog import ActivityDialog

        assert not ActivityDialog(theme)._cancel.isHidden()  # noqa: SLF001


class TestWhatItSays:
    def test_it_says_everything_works_without_one(self, theme):
        dialog = WelcomeDialog(theme)
        words = " ".join(
            label.text() for label in dialog.findChildren(type(dialog._message))  # noqa: SLF001
        )
        assert "no account at all" in words

    def test_it_admits_pulse_does_not_provide_a_server(self, theme):
        """A student who presses Create and then cannot proceed was misled."""
        dialog = WelcomeDialog(theme)
        words = " ".join(
            label.text() for label in dialog.findChildren(type(dialog._message))  # noqa: SLF001
        )
        assert "not something PULSE provides" in words

    def test_it_does_not_promise_anything_is_locked_behind_an_account(self, theme):
        dialog = WelcomeDialog(theme)
        words = " ".join(
            label.text() for label in dialog.findChildren(type(dialog._message))  # noqa: SLF001
        )
        assert "Nothing is locked behind it" in words


class TestAskingOnlyOnce:
    def test_a_fresh_install_has_not_been_asked(self, context: DataContext):
        assert SettingsService(context).account_offered() is False

    def test_answering_is_remembered(self, context: DataContext):
        settings = SettingsService(context)
        settings.set_account_offered()
        assert settings.account_offered() is True

    def test_the_choice_itself_is_not_stored(self, context: DataContext):
        """Only that they were asked. What they chose is visible elsewhere."""
        settings = SettingsService(context)
        settings.set_account_offered()
        stored = context.db.query_all(
            "SELECT key FROM user_settings WHERE key LIKE 'account.%'"
        )
        assert [row["key"] for row in stored] == [SettingKeys.ACCOUNT_OFFERED]
