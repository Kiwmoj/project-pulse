"""Pushing, pulling, conflicts and tombstones."""

from __future__ import annotations

import pytest

from pulse_server.errors import ValidationFailed
from pulse_server.sync import (
    MAX_PAYLOAD_BYTES,
    MAX_RECORDS_PER_PUSH,
    IncomingRecord,
    SyncStore,
)


@pytest.fixture
def account_id(store) -> int:
    store.execute(
        """
        INSERT INTO accounts (email, password_hash, display_name, birth_year)
        VALUES ('sam@school.test', 'x', 'Sam', 2008)
        """
    )
    new_id = int(store.scalar("SELECT id FROM accounts"))
    store.execute("INSERT INTO sync_state (account_id, revision) VALUES (?, 0)", (new_id,))
    return new_id


def record(uuid="u1", payload=None, updated_at="2026-12-01T10:00:00", deleted=False, kind="activity"):
    return IncomingRecord(
        kind=kind,
        uuid=uuid,
        payload={"km": 5} if payload is None and not deleted else payload,
        updated_at=updated_at,
        deleted=deleted,
    )


class TestPushAndPull:
    def test_a_pushed_record_comes_back(self, sync, account_id):
        sync.push(account_id, [record()], device_label="Laptop")
        pulled = sync.pull(account_id, since=0)
        assert [r["uuid"] for r in pulled.records] == ["u1"]
        assert pulled.records[0]["payload"] == {"km": 5}

    def test_the_revision_advances_once_per_write(self, sync, account_id):
        result = sync.push(account_id, [record("u1"), record("u2")])
        assert result.revision == 2

    def test_pulling_from_the_cursor_returns_nothing_new(self, sync, account_id):
        sync.push(account_id, [record()])
        latest = sync.pull(account_id, since=0).revision
        assert sync.pull(account_id, since=latest).records == []

    def test_pushing_the_same_record_twice_changes_nothing(self, sync, account_id):
        first = sync.push(account_id, [record()], device_label="Laptop")
        again = sync.push(account_id, [record()], device_label="Laptop")
        assert again.revision == first.revision
        assert [o.status for o in again.outcomes] == ["unchanged"]

    def test_paging_reports_there_is_more(self, sync, account_id):
        sync.push(account_id, [record(f"u{i}") for i in range(5)])
        page = sync.pull(account_id, since=0, limit=2)
        assert len(page.records) == 2 and page.more is True
        rest = sync.pull(account_id, since=page.revision, limit=50)
        assert len(rest.records) == 3 and rest.more is False

    def test_an_empty_push_is_allowed(self, sync, account_id):
        assert sync.push(account_id, []).revision == 0


class TestConflicts:
    def test_an_older_edit_does_not_win(self, sync, account_id):
        sync.push(account_id, [record(updated_at="2026-12-05T10:00:00")], device_label="Laptop")
        result = sync.push(
            account_id,
            [record(payload={"km": 99}, updated_at="2026-11-01T10:00:00")],
            device_label="School PC",
        )
        assert [o.status for o in result.outcomes] == ["rejected_older"]
        assert sync.pull(account_id, since=0).records[0]["payload"] == {"km": 5}

    def test_the_rejected_edit_is_kept(self, sync, account_id):
        sync.push(account_id, [record(updated_at="2026-12-05T10:00:00")], device_label="Laptop")
        sync.push(
            account_id,
            [record(payload={"km": 99}, updated_at="2026-11-01T10:00:00")],
            device_label="School PC",
        )
        kept = sync.conflicts(account_id)
        assert len(kept) == 1
        assert kept[0]["payload"] == {"km": 99}
        assert kept[0]["reason"] == "older"
        assert kept[0]["device"] == "School PC"

    def test_an_overwritten_value_from_another_device_is_kept(self, sync, account_id):
        sync.push(account_id, [record(updated_at="2026-12-01T10:00:00")], device_label="Laptop")
        sync.push(
            account_id,
            [record(payload={"km": 7}, updated_at="2026-12-05T10:00:00")],
            device_label="School PC",
        )
        kept = sync.conflicts(account_id)
        assert [c["reason"] for c in kept] == ["overwritten"]
        assert kept[0]["payload"] == {"km": 5}

    def test_the_push_says_it_replaced_another_computers_value(self, sync, account_id):
        """The losing value is on the server; the answer is the only hint of it."""
        sync.push(account_id, [record(updated_at="2026-12-01T10:00:00")], device_label="Laptop")
        result = sync.push(
            account_id,
            [record(payload={"km": 7}, updated_at="2026-12-05T10:00:00")],
            device_label="School PC",
        )
        assert result.replaced == 1
        assert [o.status for o in result.outcomes] == ["stored"]
        assert [o.replaced for o in result.outcomes] == [True]

    def test_an_ordinary_push_replaces_nothing(self, sync, account_id):
        result = sync.push(account_id, [record()], device_label="Laptop")
        assert result.replaced == 0
        assert [o.replaced for o in result.outcomes] == [False]

    def test_only_the_record_that_displaced_something_is_marked(self, sync, account_id):
        sync.push(account_id, [record("u1", updated_at="2026-12-01T10:00:00")], device_label="Laptop")
        result = sync.push(
            account_id,
            [
                record("u1", payload={"km": 7}, updated_at="2026-12-05T10:00:00"),
                record("u2", updated_at="2026-12-05T10:00:00"),
            ],
            device_label="School PC",
        )
        assert result.replaced == 1
        assert {o.uuid: o.replaced for o in result.outcomes} == {"u1": True, "u2": False}

    def test_an_older_edit_is_not_counted_as_having_replaced_anything(self, sync, account_id):
        """It lost. Nothing gave way for it, so there is nothing to announce."""
        sync.push(account_id, [record(updated_at="2026-12-05T10:00:00")], device_label="Laptop")
        result = sync.push(
            account_id,
            [record(payload={"km": 99}, updated_at="2026-11-01T10:00:00")],
            device_label="School PC",
        )
        assert result.replaced == 0
        assert result.rejected == 1

    def test_the_same_device_editing_twice_is_not_a_conflict(self, sync, account_id):
        sync.push(account_id, [record(updated_at="2026-12-01T10:00:00")], device_label="Laptop")
        sync.push(
            account_id,
            [record(payload={"km": 7}, updated_at="2026-12-05T10:00:00")],
            device_label="Laptop",
        )
        assert sync.conflicts(account_id) == []


class TestTombstones:
    def test_a_delete_travels_as_a_tombstone(self, sync, account_id):
        sync.push(account_id, [record()])
        sync.push(account_id, [record(payload=None, updated_at="2026-12-06T10:00:00", deleted=True)])
        pulled = sync.pull(account_id, since=0).records[0]
        assert pulled["deleted"] is True
        assert pulled["payload"] is None

    def test_a_deleted_record_does_not_count_as_stored(self, sync, account_id):
        sync.push(account_id, [record()])
        sync.push(account_id, [record(payload=None, updated_at="2026-12-06T10:00:00", deleted=True)])
        summary = sync.summary(account_id)
        assert summary["records"] == 0 and summary["tombstones"] == 1

    def test_an_older_delete_cannot_undo_a_newer_edit(self, sync, account_id):
        sync.push(account_id, [record(updated_at="2026-12-05T10:00:00")], device_label="Laptop")
        result = sync.push(
            account_id,
            [record(payload=None, updated_at="2026-11-01T10:00:00", deleted=True)],
            device_label="School PC",
        )
        assert [o.status for o in result.outcomes] == ["rejected_older"]
        assert sync.pull(account_id, since=0).records[0]["deleted"] is False


class TestLimits:
    def test_an_unknown_kind_is_refused(self, sync, account_id):
        with pytest.raises(ValidationFailed) as caught:
            sync.push(account_id, [record(kind="secrets")])
        assert caught.value.code == "unknown_kind"

    def test_a_record_with_no_id_is_refused(self, sync, account_id):
        with pytest.raises(ValidationFailed) as caught:
            sync.push(account_id, [record(uuid="")])
        assert caught.value.code == "bad_uuid"

    def test_a_live_record_needs_a_payload(self, sync, account_id):
        with pytest.raises(ValidationFailed) as caught:
            sync.push(account_id, [IncomingRecord("activity", "u1", None, "2026-01-01")])
        assert caught.value.code == "empty_payload"

    def test_an_oversized_payload_is_refused(self, sync, account_id):
        big = {"blob": "x" * (MAX_PAYLOAD_BYTES + 100)}
        with pytest.raises(ValidationFailed) as caught:
            sync.push(account_id, [record(payload=big)])
        assert caught.value.code == "payload_too_large"

    def test_an_oversized_batch_is_refused(self, sync, account_id):
        batch = [record(f"u{i}") for i in range(MAX_RECORDS_PER_PUSH + 1)]
        with pytest.raises(ValidationFailed) as caught:
            sync.push(account_id, batch)
        assert caught.value.code == "batch_too_large"

    def test_a_refused_batch_stores_none_of_it(self, sync, account_id):
        with pytest.raises(ValidationFailed):
            sync.push(account_id, [record("good"), record(kind="secrets", uuid="bad")])
        assert sync.pull(account_id, since=0).records == []

    def test_a_negative_cursor_is_refused(self, sync, account_id):
        with pytest.raises(ValidationFailed) as caught:
            sync.pull(account_id, since=-1)
        assert caught.value.code == "bad_cursor"


class TestIsolation:
    def test_one_account_never_sees_another(self, sync, store, account_id):
        store.execute(
            """
            INSERT INTO accounts (email, password_hash, display_name, birth_year)
            VALUES ('other@school.test', 'x', 'Other', 2008)
            """
        )
        other = int(store.scalar("SELECT id FROM accounts WHERE email = 'other@school.test'"))
        store.execute("INSERT INTO sync_state (account_id, revision) VALUES (?, 0)", (other,))
        sync.push(account_id, [record("mine", payload={"km": 1})])
        sync.push(other, [record("theirs", payload={"km": 2})])
        assert [r["uuid"] for r in sync.pull(account_id, since=0).records] == ["mine"]
        assert [r["uuid"] for r in sync.pull(other, since=0).records] == ["theirs"]
