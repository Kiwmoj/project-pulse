"""Signing in, staying signed in, and what a failed sync leaves behind.

The thread running through these: a network that fails must never cost the
student a record, and must always leave a sentence they can act on.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pulse.data.context import DataContext
from pulse.services.account_service import AccountService, describe_replaced
from pulse.services.remote import NotSignedIn, RemoteError
from pulse.services.settings_service import SettingsService
from pulse.services.sync_service import SyncService


class FakeRemote:
    """A PULSE server that does what the test tells it to."""

    def __init__(self, url: str = "http://pulse.test") -> None:
        self.base_url = url
        self.calls: list[str] = []
        self.rows: dict[tuple[str, str], dict] = {}
        self.revision = 0
        self.fail_with: Exception | None = None
        self.refresh_count = 0
        self.logged_out: list[str] = []
        self.page_size: int | None = None
        """Records per pull. ``None`` sends everything in one page."""
        self.kept: list[dict] = []
        """Values the server held on to after losing a conflict."""
        self.replaced_on_push = 0
        """How many stored records displaced another computer's value."""

    # -- helpers the service calls -------------------------------------
    def _maybe_fail(self) -> None:
        if self.fail_with is not None:
            raise self.fail_with

    def health(self):
        self.calls.append("health")
        self._maybe_fail()
        return {"status": "ok", "min_age": 13, "consent_age": 16}

    def register(self, **kwargs):
        self.calls.append("register")
        self._maybe_fail()
        return self._session(kwargs["email"], kwargs["display_name"])

    def login(self, *, email, password, device_label):
        self.calls.append("login")
        self._maybe_fail()
        return self._session(email, "Sam")

    def _session(self, email, name):
        return {
            "account": {"id": 1, "email": email, "display_name": name},
            "tokens": {
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "expires_in": 900,
            },
        }

    def refresh(self, refresh_token):
        self.calls.append("refresh")
        self.refresh_count += 1
        self._maybe_fail()
        return {
            "account": {"id": 1, "email": "sam@school.test", "display_name": "Sam"},
            "tokens": {
                "access_token": f"access-{self.refresh_count + 1}",
                "refresh_token": f"refresh-{self.refresh_count + 1}",
                "expires_in": 900,
            },
        }

    def logout(self, refresh_token):
        self.calls.append("logout")
        self._maybe_fail()
        self.logged_out.append(refresh_token)

    def me(self, token):
        self.calls.append("me")
        self._maybe_fail()
        return {"id": 1, "email": "sam@school.test", "display_name": "Sam"}

    def push(self, token, records, device_label):
        self.calls.append("push")
        self._maybe_fail()
        outcomes = []
        for record in records:
            self.revision += 1
            self.rows[(record["kind"], record["uuid"])] = {
                **record, "revision": self.revision
            }
            outcomes.append({"uuid": record["uuid"], "status": "stored"})
        return {
            "revision": self.revision,
            "outcomes": outcomes,
            "rejected_older": 0,
            "replaced": self.replaced_on_push,
        }

    def pull(self, token, *, since, limit=500):
        self.calls.append("pull")
        self._maybe_fail()
        records = sorted(
            (r for r in self.rows.values() if r["revision"] > since),
            key=lambda r: r["revision"],
        )
        more = False
        if self.page_size is not None and len(records) > self.page_size:
            records = records[: self.page_size]
            more = True
        return {
            "revision": records[-1]["revision"] if records else since,
            "records": records,
            "more": more,
        }

    def hold(self, record: dict) -> None:
        """Put a record on the server at the revision the test chooses."""
        self.rows[(record["kind"], record["uuid"])] = record
        self.revision = max(self.revision, record["revision"])

    def conflicts(self, token, *, limit=100):
        self.calls.append("conflicts")
        self._maybe_fail()
        return {"conflicts": self.kept[:limit]}


@pytest.fixture
def service(context: DataContext):
    remote = FakeRemote()
    accounts = AccountService(
        SyncService(context),
        client_factory=lambda url: remote,
        device_label="Test computer",
    )
    return accounts, remote, context


def signed_in(service):
    accounts, remote, context = service
    accounts.sign_in(
        server_url="http://pulse.test", email="sam@school.test", password="a pass phrase"
    )
    return accounts, remote, context


class TestSigningIn:
    def test_signing_in_remembers_the_account(self, service):
        accounts, _, _ = signed_in(service)
        assert accounts.signed_in() is True
        assert accounts.account().email == "sam@school.test"

    def test_registering_remembers_the_account(self, service):
        accounts, _, _ = service
        accounts.register(
            server_url="http://pulse.test",
            email="sam@school.test",
            password="a pass phrase",
            display_name="Sam",
            birth_year=2009,
        )
        assert accounts.signed_in() is True

    def test_a_refused_sign_in_leaves_no_account(self, service):
        accounts, remote, _ = service
        remote.fail_with = RemoteError("Wrong password.", code="sign_in_failed")
        with pytest.raises(RemoteError):
            accounts.sign_in(
                server_url="http://pulse.test", email="sam@school.test", password="no"
            )
        assert accounts.signed_in() is False

    def test_checking_a_server_refuses_one_that_is_not_pulse(self, service):
        accounts, remote, _ = service
        remote.health = lambda: {"status": "ok"}
        with pytest.raises(RemoteError, match="does not look like a PULSE server"):
            accounts.check_server("http://something.else")


class TestSigningOut:
    def test_signing_out_tells_the_server(self, service):
        accounts, remote, _ = signed_in(service)
        accounts.sign_out()
        assert remote.logged_out == ["refresh-1"]
        assert accounts.signed_in() is False

    def test_signing_out_works_with_no_network(self, service):
        """A student on a shared computer has to end up signed out regardless."""
        accounts, remote, _ = signed_in(service)
        remote.fail_with = RemoteError("No network.", code="unreachable", retryable=True)
        accounts.sign_out()
        assert accounts.signed_in() is False

    def test_signing_out_keeps_the_records(self, service):
        accounts, _, context = signed_in(service)
        context.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        accounts.sign_out()
        assert context.db.query_one("SELECT COUNT(*) AS n FROM exercises")["n"] == 1


class TestTokens:
    def test_a_live_token_is_reused(self, service):
        accounts, remote, _ = signed_in(service)
        assert accounts.access_token() == "access-1"
        assert remote.refresh_count == 0

    def test_an_expired_token_is_exchanged(self, service):
        accounts, remote, context = signed_in(service)
        stale = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        context.db.execute(
            "UPDATE sync_account SET access_expires_at = ? WHERE id = 1", (stale,)
        )
        assert accounts.access_token() == "access-2"
        assert remote.refresh_count == 1

    def test_a_token_about_to_expire_is_exchanged_early(self, service):
        """A slow request must not finish after its own token has died."""
        accounts, remote, context = signed_in(service)
        soon = (datetime.now(timezone.utc) + timedelta(seconds=20)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        context.db.execute(
            "UPDATE sync_account SET access_expires_at = ? WHERE id = 1", (soon,)
        )
        accounts.access_token()
        assert remote.refresh_count == 1

    def test_asking_for_a_token_while_signed_out_is_refused(self, service):
        accounts, _, _ = service
        with pytest.raises(NotSignedIn):
            accounts.access_token()


class TestSyncing:
    def test_a_sync_sends_what_is_waiting(self, service):
        accounts, remote, context = signed_in(service)
        context.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        report = accounts.sync_now()
        assert report.sent == 1
        assert report.still_waiting == 0

    def test_a_second_sync_sends_nothing(self, service):
        accounts, remote, context = signed_in(service)
        context.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        accounts.sync_now()
        again = accounts.sync_now()
        assert again.sent == 0
        assert again.describe() == "Already up to date."

    def test_syncing_while_signed_out_says_so(self, service):
        accounts, _, _ = service
        report = accounts.sync_now()
        assert "Not signed in" in report.describe()

    def test_a_network_failure_keeps_the_records_queued(self, service):
        accounts, remote, context = signed_in(service)
        context.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        remote.fail_with = RemoteError(
            "Could not reach the server.", code="unreachable", retryable=True
        )
        report = accounts.sync_now()
        assert "Could not reach" in report.describe()
        assert report.still_waiting == 1

    def test_a_network_failure_is_remembered_for_the_settings_page(self, service):
        accounts, remote, context = signed_in(service)
        remote.fail_with = RemoteError("No network.", code="unreachable", retryable=True)
        accounts.sync_now()
        assert accounts.summary()["last_error"] == "No network."

    def test_a_rejected_token_signs_out_rather_than_looping(self, service):
        accounts, remote, context = signed_in(service)
        remote.fail_with = NotSignedIn(
            "That sign-in was already refreshed.", code="refresh_reused"
        )
        report = accounts.sync_now()
        assert "already refreshed" in report.describe()
        assert accounts.signed_in() is False

    def test_a_successful_sync_clears_the_last_error(self, service):
        accounts, remote, context = signed_in(service)
        remote.fail_with = RemoteError("No network.", code="unreachable")
        accounts.sync_now()
        remote.fail_with = None
        accounts.sync_now()
        assert accounts.summary()["last_error"] is None

    def test_signing_in_as_somebody_else_resends_everything(self, service):
        accounts, remote, context = signed_in(service)
        context.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        accounts.sync_now()
        assert accounts.summary()["waiting_to_send"] == 0

        remote._session = lambda email, name: {
            "account": {"id": 2, "email": "other@school.test", "display_name": "Other"},
            "tokens": {"access_token": "a", "refresh_token": "r", "expires_in": 900},
        }
        accounts.sign_in(
            server_url="http://pulse.test",
            email="other@school.test",
            password="a pass phrase",
        )
        assert accounts.summary()["waiting_to_send"] == 1


class TestTwoComputers:
    """The bugs that only appear once a second computer has records of its own.

    Both of these were found by driving the real server, not by unit tests, and
    both are silent: the sync reports success and the student's second computer
    stays wrong.
    """

    def two_of_them(self, context: DataContext, tmp_path):
        """One account, one server, two databases."""
        remote = FakeRemote()

        def build(path):
            data = DataContext.open(path)
            accounts = AccountService(
                SyncService(data),
                client_factory=lambda url: remote,
                device_label="Test computer",
            )
            accounts.sign_in(
                server_url="http://pulse.test",
                email="sam@school.test",
                password="a pass phrase",
            )
            return data, accounts

        home = build(tmp_path / "home.db")
        school = build(tmp_path / "school.db")
        return remote, home, school

    def test_a_computer_with_records_of_its_own_still_receives(self, context, tmp_path):
        """The pull cursor must not be taken from the push response.

        A push answers with the account's revision *after* it, which counts
        this computer's own writes. Using that as the pull cursor skips
        straight past everything the other computer sent earlier: the second
        computer reports a successful sync and stays empty.
        """
        remote, (home_data, home), (school_data, school) = self.two_of_them(
            context, tmp_path
        )
        home_data.db.execute(
            "INSERT INTO exercises (name, muscle_group) VALUES ('From home','push')"
        )
        home.sync_now()

        # The school computer has five records of its own, so its push moves
        # the server's revision well past home's.
        for index in range(5):
            school_data.db.execute(
                "INSERT INTO workouts (name, focus) VALUES (?, 'strength')",
                (f"School plan {index}",),
            )
        report = school.sync_now()

        assert report.sent == 5
        landed = school_data.db.query_one(
            "SELECT name FROM exercises WHERE name = 'From home'"
        )
        assert landed is not None, (
            "the school computer pushed its own records and never received "
            "home's: the pull cursor jumped past them"
        )

    def test_pulling_back_your_own_records_queues_nothing(self, context, tmp_path):
        """Applying an identical record must not look like a local edit."""
        remote, (home_data, home), _ = self.two_of_them(context, tmp_path)
        home_data.db.execute(
            "INSERT INTO exercises (name, muscle_group) VALUES ('Mine','push')"
        )
        home.sync_now()
        assert home.summary()["waiting_to_send"] == 0

        again = home.sync_now()
        assert again.sent == 0
        assert home.summary()["waiting_to_send"] == 0

    def test_a_record_that_changed_nothing_is_not_reported_as_received(
        self, context, tmp_path
    ):
        """"Received 12" when nothing arrived is the protocol talking to itself."""
        remote, (home_data, home), _ = self.two_of_them(context, tmp_path)
        home_data.db.execute(
            "INSERT INTO exercises (name, muscle_group) VALUES ('Mine','push')"
        )
        report = home.sync_now()
        assert report.sent == 1
        assert report.received == 0
        assert report.describe() == "Synced: sent 1."

    def test_an_edit_on_one_computer_reaches_the_other(self, context, tmp_path):
        remote, (home_data, home), (school_data, school) = self.two_of_them(
            context, tmp_path
        )
        home_data.db.execute(
            "INSERT INTO exercises (name, muscle_group) VALUES ('Squat','legs')"
        )
        home.sync_now()
        school.sync_now()

        school_data.db.execute("UPDATE exercises SET notes = 'Go deeper' WHERE name = 'Squat'")
        school.sync_now()
        home.sync_now()

        assert home_data.db.query_one("SELECT notes FROM exercises")["notes"] == "Go deeper"

    def test_a_delete_on_one_computer_reaches_the_other(self, context, tmp_path):
        remote, (home_data, home), (school_data, school) = self.two_of_them(
            context, tmp_path
        )
        home_data.db.execute(
            "INSERT INTO exercises (name, muscle_group) VALUES ('Squat','legs')"
        )
        home.sync_now()
        school.sync_now()
        assert school_data.db.query_one("SELECT COUNT(*) AS n FROM exercises")["n"] == 1

        home_data.db.execute("DELETE FROM exercises")
        home.sync_now()
        report = school.sync_now()
        assert report.removed == 1
        assert school_data.db.query_one("SELECT COUNT(*) AS n FROM exercises")["n"] == 0


class TestRecordsLeftOnTheServer:
    """What a sync says when it could not take everything.

    Two different things can stop a record arriving, and the student is owed a
    different answer for each: one that is waiting on another record arrives by
    itself, and one this version cannot read never will.
    """

    def _activity(self, uuid: str, revision: int, **over) -> dict:
        payload = {
            "title": "Morning run",
            "activity_type": "run",
            "occurred_on": "2026-12-01",
            "duration_minutes": 30,
            "intensity": "moderate",
            "created_at": "2026-12-01T09:00:00",
        }
        payload.update(over)
        return {
            "kind": "activity",
            "uuid": uuid,
            "revision": revision,
            "updated_at": "2026-12-01T09:00:00.000",
            "deleted": False,
            "payload": payload,
        }

    def _set(self, uuid: str, revision: int, activity_uuid: str) -> dict:
        return {
            "kind": "exercise_set",
            "uuid": uuid,
            "revision": revision,
            "updated_at": "2026-12-01T09:00:00.000",
            "deleted": False,
            "payload": {
                "activity_id": activity_uuid,
                "exercise_id": None,
                "exercise_name": "Back squat",
                "position": 1,
                "set_number": 1,
                "reps": 5,
                "weight_kg": 60,
            },
        }

    def test_a_record_from_a_newer_pulse_is_not_stored_and_is_said_out_loud(
        self, service
    ):
        accounts, remote, context = signed_in(service)
        remote.hold(self._activity("a-new", 1, activity_type="swim"))

        report = accounts.sync_now()

        assert context.db.query_one("SELECT COUNT(*) AS n FROM activities")["n"] == 0
        assert report.unreadable == 1
        assert "left on the server" in report.describe()
        assert "Updating PULSE" in report.describe()

    def test_an_up_to_date_sync_that_left_something_behind_does_not_claim_otherwise(
        self, service
    ):
        """"Already up to date." would be a lie with a record still over there."""
        accounts, remote, _ = signed_in(service)
        remote.hold(self._activity("a-new", 1, activity_type="swim"))

        report = accounts.sync_now()

        assert report.describe() != "Already up to date."

    def test_a_set_whose_activity_is_on_a_later_page_still_arrives(self, service):
        """The cursor has to move past the page, so the set must be retried.

        The server sends in revision order. An activity edited *after* the set
        that belongs to it carries a higher revision, so it lands on a later
        page; the set is skipped when its own page is applied. The cursor moves
        on - it has to, or the pull asks for the same page forever - which
        leaves the set behind it, never to be sent again.
        """
        accounts, remote, context = signed_in(service)
        remote.hold(self._set("s-1", 5, "a-later"))
        remote.hold(self._activity("a-later", 600, title="Leg day"))
        remote.page_size = 1  # one record per page, so they cannot share one

        report = accounts.sync_now()

        activity = context.db.query_one(
            "SELECT id FROM activities WHERE sync_uuid = 'a-later'"
        )
        stored = context.db.query_one(
            "SELECT activity_id FROM exercise_sets WHERE sync_uuid = 's-1'"
        )
        assert activity is not None, "the activity should have arrived"
        assert stored is not None, "the set was lost behind the cursor"
        assert stored["activity_id"] == activity["id"]
        assert report.received == 2

    def test_a_record_still_waiting_after_the_retry_is_reported_as_waiting(
        self, service
    ):
        """Its reference is not on the server at all, so it genuinely waits."""
        accounts, remote, _ = signed_in(service)
        remote.hold(self._set("s-1", 5, "never-sent"))

        report = accounts.sync_now()

        assert report.unreadable == 0
        assert [(k, u) for k, u, _ in report.skipped] == [("exercise_set", "s-1")]

    def test_a_record_that_arrived_on_the_retry_is_not_reported_as_waiting(
        self, service
    ):
        """It is here. Saying it is still waiting would send them looking."""
        accounts, remote, _ = signed_in(service)
        remote.hold(self._set("s-1", 5, "a-later"))
        remote.hold(self._activity("a-later", 600, title="Leg day"))
        remote.page_size = 1

        report = accounts.sync_now()

        assert report.skipped == []


class TestComingBackForThemAfterAnUpdate:
    """A record left behind has to be offered again, or it is lost in practice.

    The cursor moves past an unreadable record - it has to, or the pull would
    ask for the same page forever. So the earliest revision that could not be
    read is remembered, and every later sync starts from just before it. Once
    PULSE understands the record, the next sync brings it in with nobody having
    to do anything.
    """

    def _swim(self, revision: int) -> dict:
        return {
            "kind": "activity",
            "uuid": "a-new",
            "revision": revision,
            "updated_at": "2026-12-01T09:00:00.000",
            "deleted": False,
            "payload": {
                "title": "Pool session",
                "activity_type": "swim",
                "occurred_on": "2026-12-01",
                "duration_minutes": 30,
                "intensity": "moderate",
                "created_at": "2026-12-01T09:00:00",
            },
        }

    def _accounts(self, context: DataContext, remote: FakeRemote):
        prefs = SettingsService(context)
        accounts = AccountService(
            SyncService(context),
            client_factory=lambda url: remote,
            device_label="Test computer",
            settings=prefs,
        )
        accounts.sign_in(
            server_url="http://pulse.test",
            email="sam@school.test",
            password="a pass phrase",
        )
        return accounts, prefs

    def test_where_to_resume_from_is_remembered(self, context: DataContext):
        remote = FakeRemote()
        accounts, prefs = self._accounts(context, remote)
        remote.hold(self._swim(7))

        accounts.sync_now()

        assert prefs.unreadable_from() == 7

    def test_it_arrives_once_this_version_can_read_it(self, context: DataContext):
        """The whole point of remembering: no second sign-in, no reset."""
        remote = FakeRemote()
        accounts, _ = self._accounts(context, remote)
        remote.hold(self._swim(7))
        accounts.sync_now()
        assert context.db.query_one("SELECT COUNT(*) AS n FROM activities")["n"] == 0

        # PULSE is updated: the same record now reads. Standing in for a new
        # activity type, the server corrects it to one this version knows.
        remote.rows[("activity", "a-new")]["payload"]["activity_type"] = "sport"

        report = accounts.sync_now()

        stored = context.db.query_one("SELECT title FROM activities")
        assert stored is not None, "the record should have come back"
        assert stored["title"] == "Pool session"
        assert report.received == 1

    def test_the_marker_is_cleared_once_nothing_is_left_behind(
        self, context: DataContext
    ):
        remote = FakeRemote()
        accounts, prefs = self._accounts(context, remote)
        remote.hold(self._swim(7))
        accounts.sync_now()
        assert prefs.unreadable_from() == 7

        remote.rows[("activity", "a-new")]["payload"]["activity_type"] = "sport"
        accounts.sync_now()

        assert prefs.unreadable_from() == 0

    def test_records_pulled_again_are_not_counted_twice(self, context: DataContext):
        """Re-asking must not make the status line invent arrivals."""
        remote = FakeRemote()
        accounts, _ = self._accounts(context, remote)
        remote.hold(
            {
                "kind": "activity",
                "uuid": "a-fine",
                "revision": 3,
                "updated_at": "2026-12-01T09:00:00.000",
                "deleted": False,
                "payload": {
                    "title": "Morning run",
                    "activity_type": "run",
                    "occurred_on": "2026-12-01",
                    "duration_minutes": 30,
                    "intensity": "moderate",
                    "created_at": "2026-12-01T09:00:00",
                },
            }
        )
        remote.hold(self._swim(7))
        first = accounts.sync_now()
        assert first.received == 1

        second = accounts.sync_now()

        assert second.received == 0, "the run was already here"
        assert context.db.query_one("SELECT COUNT(*) AS n FROM activities")["n"] == 1

    def test_a_sync_without_the_settings_still_works(self, context: DataContext):
        """The marker is a convenience; losing it must not break syncing."""
        remote = FakeRemote()
        accounts = AccountService(
            SyncService(context),
            client_factory=lambda url: remote,
            device_label="Test computer",
        )
        accounts.sign_in(
            server_url="http://pulse.test",
            email="sam@school.test",
            password="a pass phrase",
        )
        remote.hold(self._swim(7))

        report = accounts.sync_now()

        assert report.unreadable == 1

    def test_it_is_reported_again_on_the_next_sync(self, context: DataContext):
        """So a quiet background pass cannot swallow the only mention of it.

        The background timer usually syncs before the student presses the
        button, and it says nothing on purpose. If the record were mentioned
        once and then left behind the cursor, the only place it would ever
        appear is the log file. Because every sync resumes from in front of it,
        the message is there whenever they do look.
        """
        remote = FakeRemote()
        accounts, _ = self._accounts(context, remote)
        remote.hold(self._swim(7))
        quiet = accounts.sync_now()
        assert quiet.unreadable == 1

        later = accounts.sync_now()

        assert later.unreadable == 1
        assert "left on the server" in later.describe()


class TestBeingToldAValueWasReplaced:
    """Keeping the losing value is only half of it; saying so is the other half.

    Taking the later edit is the rule, and the value that lost is kept. But
    the student is not watching the server, a sync runs on a timer, and
    nothing used to mention it - so "kept" was indistinguishable from "gone"
    unless they happened to open Settings and press a button they had no
    reason to press.
    """

    def test_a_sync_that_replaced_a_value_reports_it(self, service):
        accounts, remote, data = signed_in(service)
        remote.replaced_on_push = 1
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")

        report = accounts.sync_now()

        assert report.replaced == 1

    def test_a_sync_that_replaced_nothing_reports_nothing(self, service):
        accounts, _, data = signed_in(service)
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")

        assert accounts.sync_now().replaced == 0

    def test_the_student_is_told_where_the_earlier_value_is(self, service):
        accounts, remote, data = signed_in(service)
        remote.replaced_on_push = 1
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")

        said = accounts.sync_now().describe()

        assert "1 earlier value from another computer was replaced" in said
        assert "Earlier versions kept on the server" in said

    def test_several_replaced_values_are_counted_and_read_as_plural(self):
        said = describe_replaced(3)
        assert said.startswith("3 earlier values from another computer were replaced")

    def test_one_reads_as_singular(self):
        assert describe_replaced(1).startswith(
            "1 earlier value from another computer was replaced"
        )

    def test_the_directions_can_be_left_off_for_a_control_that_leads_there(self):
        assert "Settings" not in describe_replaced(1, where=False)
        assert "Settings" in describe_replaced(1)

    def test_it_is_said_alongside_what_the_sync_did_not_instead_of_it(self, service):
        accounts, remote, data = signed_in(service)
        remote.replaced_on_push = 1
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")

        said = accounts.sync_now().describe()

        assert said.startswith("Synced: sent 1")
        assert "replaced" in said


class TestTheValuesSyncingReplaced:
    """A losing edit is kept on the server; this is how it reaches the student.

    The server has stored these since syncing was written. Until the student
    could read them, "kept" and "discarded" were the same thing from where
    they were sitting, which is the fault these cover.
    """

    def a_conflict(self, **changes) -> dict:
        row = {
            "id": 1,
            "kind": "journal_entry",
            "uuid": "entry-1",
            "payload": {
                "id": 7,
                "sync_uuid": "entry-1",
                "entry_date": "2026-03-04",
                "title": "Tuesday",
                "body": "What the school computer had",
                "mood": None,
                "private": True,
            },
            "updated_at": "2026-03-04 18:02:00",
            "device": "School computer",
            "lost_at": "2026-03-05 08:11:00",
            "reason": "overwritten",
        }
        row.update(changes)
        return row

    def test_nothing_replaced_is_an_empty_list_not_an_error(self, service):
        accounts, _, _ = signed_in(service)
        assert accounts.replaced_values() == []

    def test_a_replaced_value_arrives_with_its_fields(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict()]

        found = accounts.replaced_values()

        assert len(found) == 1
        kept = found[0]
        assert kept.what == "Journal entry"
        assert kept.device == "School computer"
        assert ("Title", "Tuesday") in kept.fields
        assert ("Body", "What the school computer had") in kept.fields

    def test_plumbing_and_empty_columns_are_left_out(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict()]

        shown = dict(accounts.replaced_values()[0].fields)

        # A row id means nothing to a student, and a column holding nothing
        # pushes the ones that say something off the bottom.
        assert "Id" not in shown
        assert "Sync uuid" not in shown
        assert "Mood" not in shown

    def test_a_true_column_reads_as_yes(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict()]
        assert dict(accounts.replaced_values()[0].fields)["Private"] == "yes"

    def test_a_lost_deletion_says_so_rather_than_showing_nothing(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict(payload=None, reason="older")]

        kept = accounts.replaced_values()[0]

        assert kept.was_a_deletion is True
        assert kept.fields == ()

    def test_a_record_with_only_plumbing_is_not_called_a_deletion(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict(payload={"id": 7, "sync_uuid": "entry-1"})]

        kept = accounts.replaced_values()[0]

        # Nothing to show, but it was not deleted. Saying it was would be a
        # confident wrong sentence about the student's own records.
        assert kept.fields == ()
        assert kept.was_a_deletion is False

    def test_each_reason_gets_its_own_sentence(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [
            self.a_conflict(reason="overwritten"),
            self.a_conflict(id=2, uuid="entry-2", reason="older"),
        ]

        first, second = accounts.replaced_values()

        assert "replaced it" in first.describe()
        assert "after a newer edit" in second.describe()
        for line in (first.describe(), second.describe()):
            assert "School computer" in line

    def test_a_kind_from_a_newer_pulse_still_reads(self, service):
        accounts, remote, _ = signed_in(service)
        remote.kept = [self.a_conflict(kind="sleep_log")]

        # Not a crash and not a raw "sleep_log": a newer PULSE inventing a
        # record kind must not make this screen unreadable.
        assert accounts.replaced_values()[0].what == "Sleep log"

    def test_asking_while_signed_out_refuses_rather_than_guessing(self, service):
        accounts, _, _ = service
        with pytest.raises(NotSignedIn):
            accounts.replaced_values()

    def test_a_flag_reads_as_yes_or_no_rather_than_one_or_zero(self, service):
        accounts, remote, _ = signed_in(service)
        payload = {
            "sync_uuid": "entry-1",
            "entry_date": "2026-03-04",
            "body": "What the school computer had",
            "is_milestone": 0,
            "mood": 0,
        }
        remote.kept = [self.a_conflict(payload=payload)]

        shown = dict(accounts.replaced_values()[0].fields)

        # SQLite has no boolean type, so a flag arrives as 0. The model says
        # which columns are flags; mood is not one, and a mood of 0 must not
        # be turned into "no".
        assert shown["Is milestone"] == "no"
        assert shown["Mood"] == "0"

    def test_a_flag_on_an_unknown_kind_is_left_alone_rather_than_guessed(
        self, service
    ):
        accounts, remote, _ = signed_in(service)
        remote.kept = [
            self.a_conflict(
                kind="sleep_log", payload={"hours": 7, "woke_rested": 0}
            )
        ]

        shown = dict(accounts.replaced_values()[0].fields)

        # No model, so nothing knows this is a flag. Showing the stored value
        # is honest; calling it "no" would be inventing a reading.
        assert shown["Woke rested"] == "0"

    def test_every_syncing_kind_has_a_name_a_student_can_read(self):
        from pulse.data.sync_schema import SYNC_TABLES
        from pulse.services.account_service import KIND_NAMES

        missing = [spec.kind for spec in SYNC_TABLES if spec.kind not in KIND_NAMES]
        assert missing == [], f"kinds with no readable name: {missing}"


class TestWhereThisComputerSyncs:
    """``server_url()`` with no account.

    It used to answer ``http://127.0.0.1:8000``, which is a real address and
    the wrong one: it pre-filled the sign-in field with somewhere that refuses
    every connection, and it aimed usage reports at port 8000 of the student's
    own machine. The absence of a server has to read as an absence.
    """

    def test_no_account_means_no_address(self, service):
        accounts, _, _ = service
        assert accounts.server_url() == ""

    def test_signing_in_gives_it_the_address(self, service):
        accounts, _, _ = signed_in(service)
        assert accounts.server_url() == "http://pulse.test"

    def test_signing_out_keeps_the_address(self, service):
        """Signing out is not forgetting where you belong.

        ``sign_out`` keeps the account row on purpose, so signing back in
        resumes rather than re-uploading everything. The address is part of
        that, and the student should not have to type it again.
        """
        accounts, _, _ = signed_in(service)
        accounts.sign_out()
        assert accounts.server_url() == "http://pulse.test"

    def test_no_loopback_address_is_left_as_a_sync_default(self):
        """Nothing may reintroduce a server address that points at this machine.

        ``google_sign_in`` is exempt and has to be: the OAuth redirect runs a
        one-shot listener on loopback, which is the flow Google specifies for
        a desktop application. Every other use of a loopback literal would be
        a default server, which is the thing being fixed.
        """
        from pathlib import Path

        offenders = []
        for path in Path("pulse").rglob("*.py"):
            if path.name == "google_sign_in.py":
                continue
            for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                if "127.0.0.1" in line and not line.lstrip().startswith("#"):
                    offenders.append(f"{path}:{number}")
        assert offenders == [], f"loopback address in: {offenders}"
