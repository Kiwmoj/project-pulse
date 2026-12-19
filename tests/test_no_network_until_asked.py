"""PULSE opens no connection until a student asks it to.

This used to be guaranteed by there being no network code at all. There is now,
because PULSE has optional accounts, so the guarantee has to be a test instead
of an absence. The claim it defends is the one in README and docs/privacy.md:
**a fresh install talks to nothing.** Not a licence check, not an update check,
not an analytics endpoint.

The test replaces the socket constructor with one that raises, builds the whole
interface, visits every page, and fails if anything tried to connect.
"""

from __future__ import annotations

import socket
from typing import Iterator

import pytest

from pulse.data.context import DataContext
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.theme.theme_manager import ThemeManager


class ConnectionAttempted(AssertionError):
    """Something tried to open a socket when nothing should have."""


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any attempt to open a socket a test failure."""

    def refuse(*args: object, **kwargs: object):
        raise ConnectionAttempted(
            "PULSE opened a socket without being signed in or having agreed "
            "to usage reports."
        )

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def window(
    qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(context, settings))
    yield main_window
    main_window.close()
    main_window.deleteLater()
    qt_app.processEvents()


def test_a_fresh_install_is_not_signed_in_and_not_reporting(
    context: DataContext, settings: SettingsService
) -> None:
    services = Services.build(context, settings)
    assert services.accounts.signed_in() is False
    assert services.telemetry.collecting() is False
    assert services.telemetry.notice_seen() is False


def test_building_the_window_opens_no_connection(no_network, window: MainWindow) -> None:
    assert window.current_page_key == "command_center"


def test_visiting_every_page_opens_no_connection(
    no_network, window: MainWindow
) -> None:
    for spec in NAV_PAGES:
        window.navigate(spec.key)
    assert len(window._pages) == len(NAV_PAGES)  # noqa: SLF001


def test_recording_a_report_before_the_notice_opens_no_connection(
    no_network, context: DataContext, settings: SettingsService
) -> None:
    services = Services.build(context, settings)
    assert services.telemetry.record("app_started", cold_start_ms=100) is False
    assert services.telemetry.queued() == 0


def test_a_queued_report_is_not_sent_while_reporting_is_off(
    no_network, context: DataContext, settings: SettingsService
) -> None:
    """Even with something queued, the off switch stops the sending."""
    services = Services.build(context, settings)
    services.telemetry.record_notice_shown(enabled=True)
    services.telemetry.record("app_started", cold_start_ms=100)
    services.telemetry.set_enabled(False)

    class WouldConnect:
        def send_events(self, events, client, token=None):
            raise ConnectionAttempted("sent while switched off")

    assert services.telemetry.send_queued(WouldConnect()) == 0


def test_syncing_while_signed_out_opens_no_connection(
    no_network, context: DataContext, settings: SettingsService
) -> None:
    services = Services.build(context, settings)
    report = services.accounts.sync_now()
    assert "Not signed in" in report.describe()


def test_asking_for_replaced_values_while_signed_out_opens_no_connection(
    no_network, context: DataContext, settings: SettingsService
) -> None:
    """The values syncing replaced live on a server, so there is none to ask."""
    from pulse.services.remote import NotSignedIn

    services = Services.build(context, settings)
    with pytest.raises(NotSignedIn):
        services.accounts.replaced_values()


def test_there_is_no_server_address_until_one_is_typed(
    context: DataContext, settings: SettingsService
) -> None:
    """No default PULSE server exists, so there is nowhere to report to.

    The address itself is asserted, not just the absence of an account. This
    test's claim was written before it was true: ``server_url()`` answered
    ``http://127.0.0.1:8000`` on a fresh install, which is a real address and
    one that usage reports and feedback were sent to.
    """
    services = Services.build(context, settings)
    assert services.sync.account() is None
    assert services.accounts.server_url() == ""


def test_feedback_before_an_account_opens_no_connection(
    no_network, context: DataContext, settings: SettingsService
) -> None:
    """Feedback goes to the account's server, and there is no account."""
    services = Services.build(context, settings)
    services.telemetry.record_notice_shown(enabled=True)
    assert services.accounts.server_url() == ""
