"""Signing in, staying signed in, and what a failed sync leaves behind.

The thread running through these: a network that fails must never cost the
student a record, and must always leave a sentence they can act on.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pulse.data.context import DataContext
from pulse.services.account_service import AccountService
from pulse.services.remote import NotSignedIn, RemoteError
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
        return {"revision": self.revision, "outcomes": outcomes, "rejected_older": 0}

    def pull(self, token, *, since, limit=500):
        self.calls.append("pull")
        self._maybe_fail()
        records = sorted(
            (r for r in self.rows.values() if r["revision"] > since),
            key=lambda r: r["revision"],
        )
        return {
            "revision": records[-1]["revision"] if records else since,
            "records": records,
            "more": False,
        }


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
