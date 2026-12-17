"""What PULSE reports about itself, and when it is allowed to.

These are the tests that hold the promises the notice makes. If one of them
fails, the application is collecting something it told a student it would not.
"""

from __future__ import annotations

import json

import pytest

from pulse.data.context import DataContext
from pulse.services.remote import RemoteError
from pulse.services.settings_service import SettingsService
from pulse.services.telemetry_service import (
    ALLOWED,
    MAX_QUEUE,
    NOTICE_VERSION,
    TelemetryService,
)


@pytest.fixture
def telemetry(context: DataContext) -> TelemetryService:
    return TelemetryService(context, SettingsService(context))


class Collector:
    """Stands in for the server."""

    def __init__(self) -> None:
        self.events: list[dict] = []
        self.feedback: list[dict] = []
        self.forgotten: list[str] = []

    def send_events(self, events, client, token=None):
        self.events.extend(events)
        return {"recorded": len(events)}

    def send_feedback(self, **kwargs):
        self.feedback.append(kwargs)
        return {"id": len(self.feedback)}

    def forget_install(self, install_id):
        self.forgotten.append(install_id)
        return {"removed": len(self.events)}


class Unreachable:
    def send_events(self, events, client, token=None):
        raise RemoteError("No network.", code="unreachable", retryable=True)


class TestNothingBeforeTheNotice:
    def test_reporting_is_off_on_a_new_database(self, telemetry):
        assert telemetry.notice_seen() is False
        assert telemetry.enabled() is False
        assert telemetry.collecting() is False

    def test_recording_before_the_notice_keeps_nothing(self, telemetry):
        assert telemetry.record("app_started", cold_start_ms=630) is False
        assert telemetry.queued() == 0

    def test_sending_before_the_notice_sends_nothing(self, telemetry):
        collector = Collector()
        assert telemetry.send_queued(collector) == 0
        assert collector.events == []

    def test_the_notice_version_is_remembered(self, telemetry):
        telemetry.record_notice_shown(enabled=True)
        assert telemetry.notice_seen() is True
        assert telemetry.collecting() is True

    def test_a_newer_notice_asks_again(self, telemetry, context):
        """Changing what is collected must not ride on an old agreement."""
        telemetry.record_notice_shown(enabled=True)
        SettingsService(context).set_reporting_notice_version(NOTICE_VERSION - 1)
        assert telemetry.notice_seen() is False
        assert telemetry.collecting() is False


class TestTheOffSwitch:
    def test_turning_it_off_stops_collection(self, telemetry):
        telemetry.record_notice_shown(enabled=True)
        telemetry.set_enabled(False)
        assert telemetry.record("app_started", cold_start_ms=1) is False

    def test_turning_it_off_empties_the_queue(self, telemetry):
        """Nothing may leave after the decision to stop sending."""
        telemetry.record_notice_shown(enabled=True)
        telemetry.record("app_started", cold_start_ms=1)
        assert telemetry.queued() == 1
        telemetry.set_enabled(False)
        assert telemetry.queued() == 0

    def test_declining_at_the_notice_collects_nothing(self, telemetry):
        telemetry.record_notice_shown(enabled=False)
        assert telemetry.notice_seen() is True
        assert telemetry.collecting() is False
        assert telemetry.record("crash", error_type="KeyError") is False


class TestWhatMayBeCollected:
    @pytest.fixture(autouse=True)
    def _agreed(self, telemetry):
        telemetry.record_notice_shown(enabled=True)

    def last_payload(self, context) -> dict:
        row = context.db.query_one(
            "SELECT payload FROM telemetry_queue ORDER BY id DESC LIMIT 1"
        )
        return json.loads(row["payload"])

    def test_a_declared_field_is_kept(self, telemetry, context):
        telemetry.record("app_started", cold_start_ms=630)
        assert self.last_payload(context) == {"cold_start_ms": 630}

    def test_an_undeclared_field_never_reaches_the_queue(self, telemetry, context):
        telemetry.record("app_started", cold_start_ms=630, email="sam@school.test")
        assert self.last_payload(context) == {"cold_start_ms": 630}

    def test_writing_cannot_ride_along(self, telemetry, context):
        telemetry.record(
            "app_started", cold_start_ms=1, journal_text="I felt awful today"
        )
        assert "awful" not in json.dumps(self.last_payload(context))

    def test_an_unknown_event_is_refused(self, telemetry):
        assert telemetry.record("exfiltrate", anything=1) is False
        assert telemetry.queued() == 0

    def test_a_nested_value_is_dropped(self, telemetry, context):
        telemetry.record("error", error_type="ValueError", where={"secret": 1})
        assert self.last_payload(context) == {"error_type": "ValueError"}

    def test_no_event_declares_a_free_text_field(self):
        """A field for prose is how a diary entry ends up in an analytics table."""
        suspicious = {"notes", "title", "text", "body", "message", "name", "email"}
        for kind, fields in ALLOWED.items():
            assert not (fields & suspicious), f"{kind} declares {fields & suspicious}"


class TestTheInstallId:
    def test_it_is_stable(self, telemetry):
        assert telemetry.install_id() == telemetry.install_id()

    def test_it_is_not_the_students_name_or_machine(self, telemetry):
        import socket

        identifier = telemetry.install_id()
        assert socket.gethostname().lower() not in identifier.lower()
        assert len(identifier) == 16 and all(c in "0123456789abcdef" for c in identifier)

    def test_resetting_it_breaks_the_link(self, telemetry):
        first = telemetry.install_id()
        assert telemetry.reset_install_id() != first

    def test_resetting_it_empties_the_queue(self, telemetry):
        telemetry.record_notice_shown(enabled=True)
        telemetry.record("app_started", cold_start_ms=1)
        telemetry.reset_install_id()
        assert telemetry.queued() == 0


class TestSending:
    @pytest.fixture(autouse=True)
    def _agreed(self, telemetry):
        telemetry.record_notice_shown(enabled=True)

    def test_a_successful_send_clears_what_it_sent(self, telemetry):
        telemetry.record("app_started", cold_start_ms=1)
        collector = Collector()
        assert telemetry.send_queued(collector) == 1
        assert telemetry.queued() == 0

    def test_a_failed_send_keeps_everything(self, telemetry):
        telemetry.record("app_started", cold_start_ms=1)
        assert telemetry.send_queued(Unreachable()) == 0
        assert telemetry.queued() == 1

    def test_a_crash_report_survives_to_the_next_start(self, telemetry, context):
        """The whole reason reports live in a table and not in a list."""
        telemetry.record("crash", error_type="KeyError", where="strength_lab")
        reborn = TelemetryService(context, SettingsService(context))
        collector = Collector()
        assert reborn.send_queued(collector) == 1
        assert collector.events[0]["payload"]["error_type"] == "KeyError"

    def test_the_queue_is_bounded(self, telemetry):
        for index in range(MAX_QUEUE + 40):
            telemetry.record("page_viewed", page="activity_page", draw_ms=index)
        assert telemetry.queued() == MAX_QUEUE


class TestFeedback:
    def test_feedback_sends_even_with_reporting_off(self, telemetry):
        """Declining measurement is not asking to be unable to report a bug."""
        telemetry.record_notice_shown(enabled=False)
        collector = Collector()
        telemetry.send_feedback(collector, message="The charts confused me")
        assert collector.feedback[0]["message"] == "The charts confused me"

    def test_feedback_carries_the_version_and_platform(self, telemetry):
        collector = Collector()
        telemetry.send_feedback(collector, message="Hello")
        client = collector.feedback[0]["client"]
        assert client["app_version"] and client["platform"]

    def test_forgetting_asks_the_server_and_empties_the_queue(self, telemetry):
        telemetry.record_notice_shown(enabled=True)
        telemetry.record("app_started", cold_start_ms=1)
        collector = Collector()
        telemetry.forget_everything_sent(collector)
        assert collector.forgotten == [telemetry.install_id()]
        assert telemetry.queued() == 0
