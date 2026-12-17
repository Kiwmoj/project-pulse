"""Collecting local changes and applying records that arrive.

The tests that matter most here are the ones about *not* losing a record: that
a delete travels, that a record arriving from the server is not sent straight
back, that an edit made in the same instant as a sync is still noticed, and
that a record whose parent has not arrived is left alone rather than attached
to whatever row happens to hold that id locally.
"""

from __future__ import annotations

import pytest

from pulse.data.context import DataContext
from pulse.data.sync_schema import SYNC_TABLES, SYNCED_KINDS
from pulse.services.sync_service import SyncService


@pytest.fixture
def home() -> tuple[DataContext, SyncService]:
    data = DataContext.open(":memory:")
    service = SyncService(data)
    service.remember_server("http://pulse.test")
    return data, service


@pytest.fixture
def school() -> tuple[DataContext, SyncService]:
    data = DataContext.open(":memory:")
    service = SyncService(data)
    service.remember_server("http://pulse.test")
    return data, service


class FakeServer:
    """Enough of the real server to exercise the client's half honestly."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}
        self.revision = 0

    def push(self, records: list[dict]) -> list[dict]:
        outcomes = []
        for record in records:
            key = (record["kind"], record["uuid"])
            held = self.rows.get(key)
            if held and record["updated_at"] < held["updated_at"]:
                outcomes.append({"uuid": record["uuid"], "status": "rejected_older"})
                continue
            self.revision += 1
            self.rows[key] = {**record, "revision": self.revision}
            outcomes.append({"uuid": record["uuid"], "status": "stored"})
        return outcomes

    def pull(self, since: int = 0) -> list[dict]:
        return sorted(
            (r for r in self.rows.values() if r["revision"] > since),
            key=lambda r: r["revision"],
        )


def seed_linked_records(db) -> dict[str, int]:
    """A workout, an exercise, an activity and a set that all point at each other."""
    db.execute("INSERT INTO workouts (name, focus, planned_minutes) VALUES ('Leg day','strength',45)")
    workout = db.query_one("SELECT id FROM workouts WHERE name='Leg day'")["id"]
    db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('Back squat','legs')")
    exercise = db.query_one("SELECT id FROM exercises WHERE name='Back squat'")["id"]
    db.execute(
        "INSERT INTO activities (title, activity_type, occurred_on, duration_minutes,"
        " intensity, workout_id) VALUES ('Leg day','strength','2026-12-10',45,'high',?)",
        (workout,),
    )
    activity = db.query_one("SELECT id FROM activities")["id"]
    db.execute(
        "INSERT INTO exercise_sets (activity_id, exercise_id, exercise_name, position,"
        " set_number, reps, weight_kg) VALUES (?,?,'Back squat',1,1,5,60)",
        (activity, exercise),
    )
    return {"workout": workout, "exercise": exercise, "activity": activity}


def sync_across(source: SyncService, target: SyncService, server: FakeServer, since: int = 0):
    records = source.pending()
    server.push([r.as_json() for r in records])
    source.mark_pushed(records)
    return target.apply(server.pull(since=since))


class TestOutbox:
    def test_a_new_record_is_queued(self, home):
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        assert service.pending_count() == 1

    def test_an_edit_in_the_same_instant_is_still_noticed(self, home):
        """The bug a timestamp comparison hides: no clock tick between the two."""
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        service.mark_pushed(service.pending())
        assert service.pending_count() == 0
        data.db.execute("UPDATE exercises SET notes = 'edited' WHERE id = 1")
        assert service.pending_count() == 1

    def test_a_confirmed_record_leaves_the_queue(self, home):
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        service.mark_pushed(service.pending())
        assert service.pending_count() == 0

    def test_a_record_the_server_refused_stays_queued(self, home):
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        service.mark_pushed([])  # the server accepted nothing
        assert service.pending_count() == 1

    def test_a_delete_queues_a_tombstone(self, home):
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        service.mark_pushed(service.pending())
        data.db.execute("DELETE FROM exercises WHERE id = 1")
        waiting = service.pending()
        assert [(r.kind, r.deleted) for r in waiting] == [("exercise", True)]

    def test_a_delete_always_leaves_a_tombstone_even_if_never_sent(self, home):
        """Deliberately wasteful, in the safe direction.

        A record created and deleted before any sync has never reached the
        server, so its tombstone is a no-op there. PULSE sends it anyway: the
        outbox cannot tell "never sent" from "sent, then edited", and the two
        mistakes are not equal. A needless tombstone costs one row; a missing
        one leaves a deleted record alive on the other computer.
        """
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        data.db.execute("DELETE FROM exercises WHERE id = 1")
        waiting = service.pending()
        assert [(r.kind, r.deleted) for r in waiting] == [("exercise", True)]
        assert data.db.query_one("SELECT COUNT(*) AS n FROM sync_outbox")["n"] == 0


class TestReferencesTravel:
    def test_links_survive_different_local_ids(self, home, school):
        """The whole point: row ids differ between computers."""
        home_data, home_sync = home
        school_data, school_sync = school
        seed_linked_records(home_data.db)

        # Make the school's ids differ, so a copied id would land on a decoy.
        for i in range(7):
            school_data.db.execute(
                "INSERT INTO workouts (name, focus) VALUES (?, 'strength')", (f"Decoy {i}",)
            )

        server = FakeServer()
        result = sync_across(home_sync, school_sync, server)
        assert not result.skipped

        joined = school_data.db.query_one(
            """
            SELECT s.exercise_name, a.title AS activity, w.name AS workout
            FROM exercise_sets s
            JOIN activities a ON a.id = s.activity_id
            JOIN exercises  e ON e.id = s.exercise_id
            JOIN workouts   w ON w.id = a.workout_id
            """
        )
        assert joined is not None, "the links did not survive the trip"
        assert joined["activity"] == "Leg day" and joined["workout"] == "Leg day"

    def test_a_reference_is_sent_as_a_uuid_not_a_row_id(self, home):
        home_data, home_sync = home
        seed_linked_records(home_data.db)
        sent = {r.kind: r for r in home_sync.pending()}
        activity_id = sent["exercise_set"].payload["activity_id"]
        assert isinstance(activity_id, str) and len(activity_id) == 32

    def test_an_orphan_is_skipped_rather_than_guessed(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        seed_linked_records(home_data.db)
        server = FakeServer()
        home_sync.mark_pushed(home_sync.pending())
        server.push([r.as_json() for r in []])

        # Deliver only the set, with nothing it points at.
        records = home_sync.pending()
        only_set = [
            r.as_json() for r in SyncService(home_data).pending() if r.kind == "exercise_set"
        ]
        if not only_set:
            home_data.db.execute("UPDATE exercise_sets SET notes = 'nudge' WHERE id = 1")
            only_set = [
                r.as_json() for r in home_sync.pending() if r.kind == "exercise_set"
            ]
        result = school_sync.apply(only_set)
        assert result.applied == 0
        assert len(result.skipped) == 1
        assert "waiting for its" in result.skipped[0][2]
        assert school_data.db.query_one("SELECT COUNT(*) AS n FROM exercise_sets")["n"] == 0


class TestNoEcho:
    def test_a_pulled_record_is_not_sent_back(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        seed_linked_records(home_data.db)
        server = FakeServer()
        sync_across(home_sync, school_sync, server)
        assert school_sync.pending_count() == 0

    def test_a_pulled_record_keeps_the_servers_change_time(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        home_data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        sent = home_sync.pending()[0]
        server = FakeServer()
        sync_across(home_sync, school_sync, server)
        landed = school_data.db.query_one("SELECT sync_updated_at FROM exercises")
        assert landed["sync_updated_at"] == sent.updated_at

    def test_an_edit_after_a_sync_does_travel_back(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        seed_linked_records(home_data.db)
        server = FakeServer()
        first = sync_across(home_sync, school_sync, server)

        school_data.db.execute("UPDATE activities SET notes = 'Felt strong' WHERE id = 1")
        sync_across(school_sync, home_sync, server, since=first.highest_revision)
        assert home_data.db.query_one("SELECT notes FROM activities")["notes"] == "Felt strong"


class TestDeletesTravel:
    def test_a_delete_removes_the_record_on_the_other_computer(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        home_data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        server = FakeServer()
        first = sync_across(home_sync, school_sync, server)
        assert school_data.db.query_one("SELECT COUNT(*) AS n FROM exercises")["n"] == 1

        home_data.db.execute("DELETE FROM exercises WHERE id = 1")
        result = sync_across(home_sync, school_sync, server, since=first.highest_revision)
        assert result.deleted == 1
        assert school_data.db.query_one("SELECT COUNT(*) AS n FROM exercises")["n"] == 0

    def test_applying_a_delete_does_not_send_it_back(self, home, school):
        home_data, home_sync = home
        school_data, school_sync = school
        home_data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        server = FakeServer()
        first = sync_across(home_sync, school_sync, server)
        home_data.db.execute("DELETE FROM exercises WHERE id = 1")
        sync_across(home_sync, school_sync, server, since=first.highest_revision)
        assert school_sync.pending_count() == 0

    def test_a_tombstone_sorts_after_the_edit_it_follows(self, home):
        """Or the server refuses the delete as older and the record never dies."""
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        edited = data.db.query_one("SELECT sync_updated_at FROM exercises")["sync_updated_at"]
        service.mark_pushed(service.pending())
        data.db.execute("DELETE FROM exercises WHERE id = 1")
        removed = data.db.query_one("SELECT deleted_at FROM sync_tombstones")["deleted_at"]
        assert removed >= edited


class TestTransactions:
    def test_a_batch_with_a_bad_record_still_applies_the_good_ones(self, school):
        """A record PULSE cannot read must not cost the student the rest."""
        data, service = school
        batch = [
            {"kind": "exercise", "uuid": "u1", "payload": {"name": "Good", "muscle_group": "push"},
             "updated_at": "2026-12-01 10:00:00.000", "revision": 1},
            {"kind": "exercise", "uuid": "u2", "payload": "not a record",
             "updated_at": "2026-12-01 10:00:01.000", "revision": 2},
        ]
        result = service.apply(batch)
        assert result.applied == 1
        assert len(result.skipped) == 1

    def test_an_unknown_kind_is_reported_not_dropped_silently(self, school):
        data, service = school
        result = service.apply(
            [{"kind": "from_a_newer_pulse", "uuid": "u1", "payload": {}, "updated_at": "x"}]
        )
        assert result.applied == 0
        assert result.skipped and "does not know" in result.skipped[0][2]


class TestSignOut:
    def test_signing_out_keeps_every_record(self, home):
        data, service = home
        seed_linked_records(data.db)
        before = data.db.query_one("SELECT COUNT(*) AS n FROM activities")["n"]
        service.remember_sign_in(
            server_url="http://pulse.test",
            account={"id": 1, "email": "sam@school.test", "display_name": "Sam"},
            tokens={"access_token": "a", "refresh_token": "r"},
            expires_at=None,
        )
        service.sign_out()
        assert data.db.query_one("SELECT COUNT(*) AS n FROM activities")["n"] == before
        assert service.account().signed_in is False

    def test_signing_out_keeps_the_record_identities(self, home):
        """Or signing back in re-uploads the whole history as though it were new."""
        data, service = home
        data.db.execute("INSERT INTO exercises (name, muscle_group) VALUES ('A','push')")
        identity = data.db.query_one("SELECT sync_uuid FROM exercises")["sync_uuid"]
        service.sign_out()
        assert data.db.query_one("SELECT sync_uuid FROM exercises")["sync_uuid"] == identity

    def test_a_different_account_starts_from_scratch(self, home):
        data, service = home
        seed_linked_records(data.db)
        service.mark_pushed(service.pending())
        assert service.pending_count() == 0
        service.forget_everything_synced()
        assert service.pending_count() == 4


class TestSchemaAgreement:
    def test_every_synced_table_has_its_sync_columns(self, home):
        data, _ = home
        for spec in SYNC_TABLES:
            columns = {r["name"] for r in data.db.query_all(f"PRAGMA table_info({spec.table})")}
            assert {"sync_uuid", "sync_updated_at"} <= columns, spec.table

    def test_every_synced_table_has_three_triggers(self, home):
        data, _ = home
        for spec in SYNC_TABLES:
            triggers = data.db.query_all(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name = ?",
                (spec.table,),
            )
            assert len(triggers) == 3, f"{spec.table} has {len(triggers)} triggers"

    def test_settings_are_not_among_the_synced_tables(self):
        """The window position belongs to the computer, not the student."""
        assert "user_settings" not in {spec.table for spec in SYNC_TABLES}
        assert "setting" not in SYNCED_KINDS
