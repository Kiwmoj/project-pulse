"""What usage reports are allowed to carry, and what reaches the digest."""

from __future__ import annotations

import pytest

from pulse_server.errors import ValidationFailed
from pulse_server.storage import loads
from pulse_server.telemetry import (
    MAX_EVENTS_PER_BATCH,
    ClientInfo,
    IncomingEvent,
    clean_payload,
)

CLIENT = ClientInfo(
    install_id="9f2c81a4bd7e4410", app_version="1.0.0", platform="win32", schema_version=12
)


def last_payload(store):
    return loads(store.scalar("SELECT payload FROM telemetry_events ORDER BY id DESC LIMIT 1"))


class TestPayloadWhitelist:
    def test_declared_fields_are_kept(self):
        kept = clean_payload("app_started", {"cold_start_ms": 630, "schema_version": 12})
        assert kept == {"cold_start_ms": 630, "schema_version": 12}

    def test_undeclared_fields_are_dropped(self):
        kept = clean_payload("app_started", {"cold_start_ms": 630, "email": "sam@school.test"})
        assert kept == {"cold_start_ms": 630}

    def test_a_journal_entry_cannot_ride_along(self, telemetry, store):
        telemetry.record_events(
            [IncomingEvent("app_started", {"cold_start_ms": 1, "journal_text": "I felt awful"})],
            client=CLIENT,
        )
        stored = last_payload(store)
        assert "journal_text" not in stored
        assert "awful" not in str(stored)

    def test_nested_structures_are_dropped(self):
        kept = clean_payload("error", {"error_type": "ValueError", "extra": {"secret": 1}})
        assert kept == {"error_type": "ValueError"}

    def test_a_sentence_in_a_name_field_is_dropped(self):
        kept = clean_payload("page_viewed", {"page": "I wrote a whole sentence", "draw_ms": 40})
        assert kept == {"draw_ms": 40}

    def test_a_proper_page_key_is_kept(self):
        assert clean_payload("page_viewed", {"page": "activity_page"})["page"] == "activity_page"

    def test_an_unknown_event_kind_is_refused(self):
        with pytest.raises(ValidationFailed) as caught:
            clean_payload("exfiltrate", {})
        assert caught.value.code == "unknown_event"


class TestIntake:
    def test_events_are_recorded(self, telemetry, store):
        assert telemetry.record_events([IncomingEvent("app_started", {})], client=CLIENT) == 1
        assert store.scalar("SELECT COUNT(*) FROM telemetry_events") == 1

    def test_an_empty_batch_writes_nothing(self, telemetry, store):
        assert telemetry.record_events([], client=CLIENT) == 0
        assert store.scalar("SELECT COUNT(*) FROM telemetry_events") == 0

    def test_an_oversized_batch_is_refused(self, telemetry):
        batch = [IncomingEvent("app_started", {})] * (MAX_EVENTS_PER_BATCH + 1)
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_events(batch, client=CLIENT)
        assert caught.value.code == "batch_too_large"

    @pytest.mark.parametrize("install_id", ["short", "", "x" * 65])
    def test_an_implausible_install_id_is_refused(self, telemetry, install_id):
        bad = ClientInfo(install_id=install_id, app_version="1.0.0", platform="win32")
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_events([IncomingEvent("app_started", {})], client=bad)
        assert caught.value.code == "bad_install_id"


class TestFeedback:
    def test_a_message_is_stored_whole(self, telemetry, store):
        written = "The charts confused me but the training page is great."
        telemetry.record_feedback(message=written, client=CLIENT, rating=4, category="confusing")
        assert store.scalar("SELECT message FROM feedback_messages") == written

    def test_an_empty_message_is_refused(self, telemetry):
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_feedback(message="   ", client=CLIENT)
        assert caught.value.code == "empty_message"

    def test_an_impossible_rating_is_refused(self, telemetry):
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_feedback(message="hello", client=CLIENT, rating=9)
        assert caught.value.code == "bad_rating"

    def test_an_unknown_category_is_refused(self, telemetry):
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_feedback(message="hello", client=CLIENT, category="rant")
        assert caught.value.code == "bad_category"

    def test_an_overlong_message_is_refused(self, telemetry):
        with pytest.raises(ValidationFailed) as caught:
            telemetry.record_feedback(message="x" * 5000, client=CLIENT)
        assert caught.value.code == "message_too_long"


class TestDigest:
    def test_it_counts_installs_and_events(self, telemetry):
        telemetry.record_events([IncomingEvent("app_started", {})], client=CLIENT)
        digest = telemetry.digest(days=7)
        assert digest["installs_seen"] == 1 and digest["events"] == 1

    def test_it_groups_errors(self, telemetry):
        telemetry.record_events(
            [
                IncomingEvent("crash", {"error_type": "KeyError", "where": "strength_lab"}),
                IncomingEvent("crash", {"error_type": "KeyError", "where": "strength_lab"}),
            ],
            client=CLIENT,
        )
        errors = telemetry.digest()["errors"]
        assert len(errors) == 1 and errors[0]["n"] == 2

    def test_it_lists_written_feedback(self, telemetry):
        telemetry.record_feedback(message="Please add a dark theme", client=CLIENT, rating=5)
        feedback = telemetry.digest()["feedback"]
        assert feedback[0]["message"] == "Please add a dark theme"

    def test_it_counts_what_is_still_unhandled(self, telemetry):
        new_id = telemetry.record_feedback(message="A bug report", client=CLIENT)
        assert telemetry.digest()["feedback_waiting"] == 1
        assert telemetry.mark_handled(new_id) is True
        assert telemetry.digest()["feedback_waiting"] == 0

    def test_marking_the_same_message_twice_changes_nothing(self, telemetry):
        new_id = telemetry.record_feedback(message="A bug report", client=CLIENT)
        telemetry.mark_handled(new_id)
        assert telemetry.mark_handled(new_id) is False


class TestForgetting:
    def test_an_install_can_take_back_everything_it_sent(self, telemetry, store):
        telemetry.record_events([IncomingEvent("app_started", {})], client=CLIENT)
        telemetry.record_feedback(message="Something", client=CLIENT)
        assert telemetry.forget_install(CLIENT.install_id) == 2
        assert store.scalar("SELECT COUNT(*) FROM telemetry_events") == 0
        assert store.scalar("SELECT COUNT(*) FROM feedback_messages") == 0

    def test_forgetting_one_install_leaves_another_alone(self, telemetry, store):
        other = ClientInfo(install_id="other-install-id-01", app_version="1.0.0", platform="win32")
        telemetry.record_events([IncomingEvent("app_started", {})], client=CLIENT)
        telemetry.record_events([IncomingEvent("app_started", {})], client=other)
        telemetry.forget_install(CLIENT.install_id)
        assert store.scalar("SELECT COUNT(*) FROM telemetry_events") == 1
