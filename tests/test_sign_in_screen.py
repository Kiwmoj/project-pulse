"""The sign-in screen: how it looks, and the promise that it is not a gate.

The layout is the familiar one - centred card, mark at the top, a large plain
heading, fields under it, quiet actions as text beside the one button that
submits. Familiar is the point: there is exactly one thing to do and it is
obvious which.

What it must never be is somebody else's screen. A sign-in page dressed as a
company's own, asking for a password, is the shape of a phishing page, and the
people most likely to be caught are the people this is for.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QPushButton

from pulse.data.context import DataContext
from pulse.services.account_service import AccountService
from pulse.services.settings_service import SettingKeys, SettingsService
from pulse.services.sync_service import SyncService
from pulse.ui.dialogs.account_dialog import (
    CREATE,
    SIGN_IN,
    WITHOUT,
    AccountDialog,
)
from pulse.ui.theme.theme_manager import ThemeManager


class FakeRemote:
    def __init__(self, url: str) -> None:
        self.base_url = url

    def health(self) -> dict:
        return {"status": "ok", "min_age": 13, "consent_age": 16}


@pytest.fixture
def theme(qt_app, settings: SettingsService) -> ThemeManager:
    manager = ThemeManager(qt_app, settings)
    manager.apply()
    return manager


@pytest.fixture
def accounts(context: DataContext) -> AccountService:
    return AccountService(
        SyncService(context), client_factory=FakeRemote, device_label="Test"
    )


def screen(theme, accounts, **kwargs) -> AccountDialog:
    return AccountDialog(theme, accounts, **kwargs)


def all_text(dialog: AccountDialog) -> str:
    from PySide6.QtWidgets import QLabel

    return " ".join(label.text() for label in dialog.findChildren(QLabel))


class TestTheLook:
    def test_there_is_no_second_smaller_heading_above_the_big_one(self, theme, accounts):
        """The header bar would compete with the heading the screen leads on."""
        assert screen(theme, accounts)._header.isHidden()  # noqa: SLF001

    def test_it_leads_with_a_heading_and_a_line_under_it(self, theme, accounts):
        dialog = screen(theme, accounts)
        assert dialog._heading.text() == "Sign in"  # noqa: SLF001
        assert dialog._subheading.text()  # noqa: SLF001

    def test_creating_an_account_says_so(self, theme, accounts):
        dialog = screen(theme, accounts, mode=CREATE)
        assert dialog._heading.text() == "Create your account"  # noqa: SLF001

    def test_one_button_submits_and_the_rest_are_text(self, theme, accounts):
        dialog = screen(theme, accounts)
        visible = [
            b for b in dialog.findChildren(QPushButton) if not b.isHidden()
        ]
        primary = [b for b in visible if b.objectName() == "PrimaryButton"]
        assert len(primary) == 1, "exactly one thing should look like the action"
        assert primary[0].text() == "Sign in"

    def test_the_duplicate_cancel_is_gone(self, theme, accounts):
        assert screen(theme, accounts)._cancel.isHidden()  # noqa: SLF001


class TestItIsOursNotSomebodyElses:
    def test_it_names_pulse_and_no_other_company(self, theme, accounts):
        """Borrowing a layout is fine. Borrowing a brand is a phishing page."""
        words = all_text(screen(theme, accounts)).lower()
        for impersonated in ("google", "gmail", "microsoft", "apple", "facebook"):
            assert impersonated not in words

    def test_the_mark_is_drawn_from_our_own_asset(self, theme, accounts):
        dialog = screen(theme, accounts)
        marks = [
            label for label in dialog.findChildren(type(dialog._heading))  # noqa: SLF001
            if label.pixmap() is not None and not label.pixmap().isNull()
        ]
        assert marks, "the screen should show the PULSE mark"


class TestItIsNotAGate:
    def test_without_an_account_is_offered_at_start_up(self, theme, accounts):
        dialog = screen(theme, accounts, offer_without_account=True)
        assert not dialog._without_block.isHidden()  # noqa: SLF001

    def test_and_not_offered_from_settings(self, theme, accounts):
        """There, they already have the application open and chose to come."""
        dialog = screen(theme, accounts)
        assert dialog._without_block.isHidden()  # noqa: SLF001

    def test_it_explains_that_nothing_is_lost(self, theme, accounts):
        words = all_text(screen(theme, accounts, offer_without_account=True))
        assert "works without one" in words
        assert "without losing anything" in words

    def test_choosing_it_closes_the_screen(self, theme, accounts):
        dialog = screen(theme, accounts, offer_without_account=True)
        dialog._chose_without()  # noqa: SLF001
        assert dialog.choice == WITHOUT

    def test_closing_the_screen_means_the_same(self, theme, accounts):
        dialog = screen(theme, accounts, offer_without_account=True)
        dialog.reject()
        assert dialog.choice == WITHOUT

    def test_the_default_before_anything_is_pressed(self, theme, accounts):
        assert screen(theme, accounts).choice == WITHOUT


class TestItAdmitsWhatPulseDoesNotProvide:
    def test_it_says_pulse_does_not_run_a_server(self, theme, accounts):
        """Filling this in and then finding there is nowhere to send it."""
        assert "does not run one of these" in all_text(screen(theme, accounts))

    def test_the_address_box_starts_empty(self, theme, accounts):
        """The hint and a pre-filled address cannot both be telling the truth.

        It used to arrive holding ``http://127.0.0.1:8000`` - this computer,
        on a port almost nobody is serving - directly under a line saying
        PULSE does not run a server. Whoever pressed the button got a
        connection refused from an address they never typed.
        """
        assert screen(theme, accounts)._server.text() == ""  # noqa: SLF001

    def test_but_it_shows_an_example_of_what_goes_there(self, theme, accounts):
        """Empty is only honest if the shape of the answer is still clear."""
        field = screen(theme, accounts)._server  # noqa: SLF001
        assert field.placeholderText() == "https://pulse.example.com"

    def test_an_empty_address_is_refused_before_anything_is_sent(
        self, theme, accounts
    ):
        dialog = screen(theme, accounts)
        dialog._email.setText("sam@school.test")  # noqa: SLF001
        dialog._password.setText("a pass phrase")  # noqa: SLF001
        assert "Enter the address of your PULSE server." in dialog.validate()


class TestSwitchingBetweenTheTwo:
    def test_the_other_mode_is_one_press_away(self, theme, accounts):
        dialog = screen(theme, accounts)
        assert dialog._switch.text() == "Create an account"  # noqa: SLF001
        dialog._flip()  # noqa: SLF001
        assert dialog._mode == CREATE  # noqa: SLF001
        assert dialog._switch.text() == "I already have an account"  # noqa: SLF001

    def test_name_and_birth_year_only_appear_when_creating(self, theme, accounts):
        dialog = screen(theme, accounts)
        assert dialog._name_field.isHidden()  # noqa: SLF001
        dialog._flip()  # noqa: SLF001
        assert not dialog._name_field.isHidden()  # noqa: SLF001


class TestAgeRules:
    def test_too_young_is_refused_before_the_server_is_troubled(self, theme, accounts):
        dialog = screen(theme, accounts, mode=CREATE)
        dialog._birth_year.setValue(dialog._birth_year.value() + 5)  # noqa: SLF001
        dialog._email.setText("sam@school.test")  # noqa: SLF001
        dialog._password.setText("a long pass phrase")  # noqa: SLF001
        dialog._name.setText("Sam")  # noqa: SLF001
        assert any("and over" in p for p in dialog.validate())

    def test_a_guardian_is_asked_for_under_sixteen(self, theme, accounts):
        dialog = screen(theme, accounts, mode=CREATE)
        dialog._birth_year.setValue(dialog._birth_year.value() + 2)  # noqa: SLF001
        dialog._email.setText("sam@school.test")  # noqa: SLF001
        dialog._password.setText("a long pass phrase")  # noqa: SLF001
        dialog._name.setText("Sam")  # noqa: SLF001
        assert any("guardian" in p for p in dialog.validate())
        assert not dialog._guardian_field.isHidden()  # noqa: SLF001


class TestAskingOnlyOnce:
    def test_a_fresh_install_has_not_been_asked(self, context: DataContext):
        assert SettingsService(context).account_offered() is False

    def test_answering_is_remembered(self, context: DataContext):
        settings = SettingsService(context)
        settings.set_account_offered()
        assert settings.account_offered() is True

    def test_only_that_it_asked_is_stored(self, context: DataContext):
        settings = SettingsService(context)
        settings.set_account_offered()
        stored = context.db.query_all(
            "SELECT key FROM user_settings WHERE key LIKE 'account.%'"
        )
        assert [row["key"] for row in stored] == [SettingKeys.ACCOUNT_OFFERED]


class TestTheServerNote:
    """What the screen says about the server it is pointed at."""

    def test_the_disclaimer_survives_the_server_answering(self, theme, accounts):
        """It used to be overwritten by the server's age rules.

        Those rules are not news - they are enforced at the birth-year field
        with an explanation beside it. That PULSE does not provide a server is
        the thing a student cannot work out for themselves, so it stays.
        """
        dialog = screen(theme, accounts)
        dialog._server_answered(  # noqa: SLF001
            {"min_age": 13, "consent_age": 16, "registration_open": True,
             "can_send_email": True}
        )
        assert "does not run one of these" in all_text(dialog)

    def test_a_healthy_server_adds_no_clutter(self, theme, accounts):
        dialog = screen(theme, accounts)
        dialog._server_answered(  # noqa: SLF001
            {"min_age": 13, "consent_age": 16, "registration_open": True,
             "can_send_email": True}
        )
        assert dialog._server_note.isHidden()  # noqa: SLF001

    def test_a_server_that_cannot_email_says_so(self, theme, accounts):
        """Otherwise the account is made and then silently never works."""
        dialog = screen(theme, accounts)
        dialog._server_answered(  # noqa: SLF001
            {"min_age": 13, "consent_age": 16, "registration_open": True,
             "can_send_email": False}
        )
        assert not dialog._server_note.isHidden()  # noqa: SLF001
        assert "not be able to sync" in dialog._server_note.text()  # noqa: SLF001

    def test_a_closed_server_says_so(self, theme, accounts):
        dialog = screen(theme, accounts)
        dialog._server_answered(  # noqa: SLF001
            {"min_age": 13, "consent_age": 16, "registration_open": False,
             "can_send_email": True}
        )
        assert "not taking new accounts" in dialog._server_note.text()  # noqa: SLF001

    def test_an_unreachable_server_shows_the_reason(self, theme, accounts):
        from pulse.services.remote import RemoteError

        dialog = screen(theme, accounts)
        dialog._server_unreachable(  # noqa: SLF001
            RemoteError("Could not find pulse.test.", code="dns_failed")
        )
        assert "Could not find" in dialog._server_note.text()  # noqa: SLF001


class TestTheServerAddressGetsOutOfTheWay:
    """Once this computer knows its server, the address is not a question.

    It is a setting, and a setting on a sign-in screen is clutter in the one
    place clutter costs most - so it collapses to a line of text with a way
    back to it.
    """

    def test_it_is_a_field_when_nothing_is_known(self, theme, accounts):
        dialog = screen(theme, accounts)
        assert not dialog._server_field.isHidden()  # noqa: SLF001
        assert dialog._server_line.isHidden()  # noqa: SLF001

    def test_it_collapses_once_a_server_is_remembered(self, theme, context):
        from pulse.services.sync_service import SyncService

        sync = SyncService(context)
        sync.remember_server("https://pulse.example.com")
        service = AccountService(sync, client_factory=FakeRemote, device_label="T")
        dialog = AccountDialog(theme, service)
        assert dialog._server_field.isHidden()  # noqa: SLF001
        assert not dialog._server_line.isHidden()  # noqa: SLF001

    def test_the_collapsed_line_still_names_the_server(self, theme, context):
        """Signing in to the wrong server should be visible, not hidden."""
        from pulse.services.sync_service import SyncService

        sync = SyncService(context)
        sync.remember_server("https://pulse.example.com")
        service = AccountService(sync, client_factory=FakeRemote, device_label="T")
        dialog = AccountDialog(theme, service)
        assert "pulse.example.com" in dialog._server_line.text()  # noqa: SLF001

    def test_there_is_a_way_back_to_editing_it(self, theme, context):
        from pulse.services.sync_service import SyncService

        sync = SyncService(context)
        sync.remember_server("https://pulse.example.com")
        service = AccountService(sync, client_factory=FakeRemote, device_label="T")
        dialog = AccountDialog(theme, service)
        assert "Change" in dialog._server_line.text()  # noqa: SLF001
        dialog._show_server_field()  # noqa: SLF001
        assert not dialog._server_field.isHidden()  # noqa: SLF001
