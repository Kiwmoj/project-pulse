"""Syncing and sending reports without anybody pressing a button.

All of this machinery existed and was tested before anything called it: the
reports queued locally and were never sent, and syncing happened only when a
student opened Settings and pressed a button. From where the student stands
that is indistinguishable from a feature that does not work, so these tests
are about it actually running - and, just as much, about it staying silent on
a computer that has never been pointed at a server.
"""

from __future__ import annotations

import pytest

from pulse.data.context import DataContext
from pulse.services.account_service import SyncReport
from pulse.services.registry import Services
from pulse.services.remote import RemoteError
from pulse.services.settings_service import SettingsService
from pulse.ui.background import INTERVAL_MS, BackgroundWork, Outcome


@pytest.fixture
def services(context: DataContext, settings: SettingsService) -> Services:
    return Services.build(context, settings)


@pytest.fixture
def background(qt_app, services: Services) -> BackgroundWork:
    return BackgroundWork(services)


def point_at_a_server(context: DataContext) -> None:
    context.db.execute(
        "INSERT INTO sync_account (id, server_url) VALUES (1, 'https://pulse.test')"
    )


def sign_in(context: DataContext) -> None:
    point_at_a_server(context)
    context.db.execute(
        """
        UPDATE sync_account
        SET email = 'sam@school.test', refresh_token = 'r', account_id = 1
        WHERE id = 1
        """
    )


class TestItStaysSilentUntilAsked:
    def test_a_fresh_install_has_nothing_to_do(self, background):
        assert background._anything_to_do() is False  # noqa: SLF001

    def test_a_server_alone_is_not_enough(self, background, context):
        """Entering an address is not signing in, and not agreeing to reports."""
        point_at_a_server(context)
        assert background._anything_to_do() is False  # noqa: SLF001

    def test_signing_in_is_enough(self, background, context):
        sign_in(context)
        assert background._anything_to_do() is True  # noqa: SLF001

    def test_agreeing_to_reports_is_enough(self, background, context, services):
        point_at_a_server(context)
        services.telemetry.record_notice_shown(enabled=True)
        assert background._anything_to_do() is True  # noqa: SLF001

    def test_reports_agreed_but_no_server_is_not(self, background, services):
        """There is nowhere to send them, so nothing is attempted."""
        services.telemetry.record_notice_shown(enabled=True)
        assert background._anything_to_do() is False  # noqa: SLF001


class TestThePass:
    def test_it_syncs_when_signed_in(self, background, context, services, monkeypatch):
        sign_in(context)
        calls = []
        monkeypatch.setattr(
            services.accounts, "sync_now", lambda: calls.append(1) or SyncReport(sent=2)
        )
        monkeypatch.setattr(services.accounts, "signed_in", lambda: True)
        outcome = background._pass()  # noqa: SLF001
        assert calls == [1]
        assert outcome.report.sent == 2

    def test_it_sends_queued_reports(self, background, context, services, monkeypatch):
        point_at_a_server(context)
        services.telemetry.record_notice_shown(enabled=True)
        services.telemetry.record("app_started", cold_start_ms=100)
        monkeypatch.setattr(services.telemetry, "send_queued", lambda *a, **k: 1)
        outcome = background._pass()  # noqa: SLF001
        assert outcome.reports_sent == 1

    def test_a_network_failure_is_carried_not_raised(
        self, background, context, services, monkeypatch
    ):
        sign_in(context)
        monkeypatch.setattr(services.accounts, "signed_in", lambda: True)

        def refuse():
            raise RemoteError("No network.", code="unreachable", retryable=True)

        monkeypatch.setattr(services.accounts, "sync_now", refuse)
        outcome = background._pass()  # noqa: SLF001
        assert outcome.error == "No network."

    def test_a_failed_sync_does_not_stop_the_reports(
        self, background, context, services, monkeypatch
    ):
        sign_in(context)
        services.telemetry.record_notice_shown(enabled=True)
        monkeypatch.setattr(services.accounts, "signed_in", lambda: True)

        def refuse():
            raise RemoteError("No network.", code="unreachable")

        monkeypatch.setattr(services.accounts, "sync_now", refuse)
        monkeypatch.setattr(services.telemetry, "send_queued", lambda *a, **k: 3)
        outcome = background._pass()  # noqa: SLF001
        assert outcome.reports_sent == 3


class TestScheduling:
    def test_it_does_not_run_on_construction(self, background):
        assert background.busy is False

    def test_stopping_prevents_the_next_run(self, background):
        background.start()
        background.stop()
        assert background._timer.isActive() is False  # noqa: SLF001

    def test_a_second_request_while_busy_is_refused(self, background):
        background._running = True  # noqa: SLF001
        assert background.request_now() is False

    def test_the_interval_is_not_punishing(self):
        """Every minute over a school network is not neighbourly."""
        assert INTERVAL_MS >= 5 * 60_000


class TestOutcome:
    def test_nothing_happening_is_reported_as_nothing(self):
        assert Outcome().did_anything is False

    def test_a_sync_that_moved_records_counts(self):
        assert Outcome(report=SyncReport(sent=1)).did_anything is True

    def test_sending_reports_counts(self):
        assert Outcome(reports_sent=2).did_anything is True
