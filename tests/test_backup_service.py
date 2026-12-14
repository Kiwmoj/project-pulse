"""Backup and restore.

Restoring is the one operation in Pulse that can destroy a student's
records, so these tests are mostly about what happens before and around it:
the safety copy that is always written first, the refusals that stop a bad
file being half read, and the report of anything the file holds that this
build cannot put back.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pulse.core.errors import PulseError
from pulse.data.context import DataContext
from pulse.data.migrations import TARGET_SCHEMA_VERSION
from pulse.data.models import Activity, JournalEntry, UserProfile
from pulse.services.backup_service import FORMAT_NAME, BackupService

TODAY = date(2026, 3, 11)


@pytest.fixture
def stored(file_db) -> DataContext:
    """A context on a real file, so a safety copy has a folder to go in."""
    return DataContext(file_db)


@pytest.fixture
def backups(stored: DataContext) -> BackupService:
    return BackupService(stored)


def _activity(context: DataContext, title: str = "Evening run") -> Activity:
    return context.activities.add(
        Activity(
            title=title,
            activity_type="run",
            occurred_on=TODAY,
            duration_minutes=40,
        )
    )


# ------------------------------------------------------------------ writing


def test_a_backup_holds_every_record_and_says_what_it_holds(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored)
    stored.journal.add(JournalEntry(entry_date=TODAY, body="Good run."))

    summary = backups.write_backup(tmp_path / "backup.json")

    payload = json.loads(summary.path.read_text(encoding="utf-8"))
    assert payload["format"] == FORMAT_NAME
    assert payload["schema_version"] == TARGET_SCHEMA_VERSION
    assert payload["tables"]["activities"][0]["title"] == "Evening run"
    assert summary.counts["activities"] == 1
    assert summary.total_records >= 2
    assert "record" in summary.summary


def test_the_backup_file_is_readable_text_the_student_owns(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored)

    summary = backups.write_backup(tmp_path / "backup.json")
    text = summary.path.read_text(encoding="utf-8")

    assert text.startswith("{")
    assert "Evening run" in text
    assert summary.size_bytes > 0


def test_a_failed_write_leaves_the_old_file_alone(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    target = tmp_path / "folder"
    target.mkdir()

    with pytest.raises(PulseError):
        backups.write_backup(target)

    assert target.is_dir()


# ------------------------------------------------------------------ reading


def test_reading_a_backup_changes_nothing_and_reports_what_is_in_it(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored)
    path = backups.write_backup(tmp_path / "backup.json").path

    plan = backups.read_plan(path)

    assert plan.can_restore
    assert not plan.has_losses
    assert plan.summary.counts["activities"] == 1
    assert stored.db.row_count("activities") == 1


def test_a_file_that_is_not_a_backup_is_refused_with_the_reason(
    backups: BackupService, tmp_path: Path
) -> None:
    note = tmp_path / "notes.txt"
    note.write_text("just some notes", encoding="utf-8")

    with pytest.raises(PulseError) as caught:
        backups.read_plan(note)

    assert "not a Pulse backup" in str(caught.value)


def test_json_that_is_not_a_pulse_backup_is_refused(
    backups: BackupService, tmp_path: Path
) -> None:
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"hello": "world"}), encoding="utf-8")

    with pytest.raises(PulseError) as caught:
        backups.read_plan(other)

    assert "not a Pulse backup file" in str(caught.value)


def test_a_missing_file_is_said_to_be_missing(
    backups: BackupService, tmp_path: Path
) -> None:
    with pytest.raises(PulseError) as caught:
        backups.read_plan(tmp_path / "nothing.json")

    assert "no file" in str(caught.value)


def test_a_backup_from_a_newer_build_is_refused_rather_than_half_read(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    path = backups.write_backup(tmp_path / "backup.json").path
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["schema_version"] = TARGET_SCHEMA_VERSION + 5
    path.write_text(json.dumps(payload), encoding="utf-8")

    plan = backups.read_plan(path)

    assert not plan.can_restore
    assert "newer version of Pulse" in plan.refusal
    with pytest.raises(PulseError):
        backups.restore(path)


def test_a_table_this_build_does_not_have_is_named_rather_than_skipped(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    path = backups.write_backup(tmp_path / "backup.json").path
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["tables"]["dream_journal"] = [{"id": 1, "text": "flying"}]
    payload["tables"]["activities"] = [
        dict(row, moon_phase="waxing") for row in payload["tables"]["activities"]
    ] or [{"id": 1, "title": "x", "occurred_on": "2026-03-11", "moon_phase": "waxing"}]
    path.write_text(json.dumps(payload), encoding="utf-8")

    plan = backups.read_plan(path)

    assert plan.has_losses
    assert "dream_journal" in plan.unknown_tables
    assert ("activities", "moon_phase") in plan.unknown_columns
    assert "would not be restored" in plan.loss_note


# ---------------------------------------------------------------- restoring


def test_restoring_puts_the_records_back(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored, "Morning run")
    path = backups.write_backup(tmp_path / "backup.json").path
    stored.activities.delete(1)
    assert stored.db.row_count("activities") == 0

    result = backups.restore(path)

    assert stored.db.row_count("activities") == 1
    assert stored.activities.list_recent(limit=1)[0].title == "Morning run"
    assert result.restored["activities"] == 1


def test_restoring_copies_what_was_there_before_it_replaces_anything(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored, "The one that was there")
    path = backups.write_backup(tmp_path / "backup.json").path
    stored.activities.delete(1)
    _activity(stored, "The one that would be lost")

    result = backups.restore(path)

    assert result.safety_copy.exists()
    saved = json.loads(result.safety_copy.read_text(encoding="utf-8"))
    titles = [row["title"] for row in saved["tables"]["activities"]]
    assert titles == ["The one that would be lost"]
    assert "copied to" in result.summary


def test_restoring_replaces_rather_than_merges(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored, "In the backup")
    path = backups.write_backup(tmp_path / "backup.json").path
    _activity(stored, "Added afterwards")

    backups.restore(path)

    titles = [item.title for item in stored.activities.list_recent(limit=10)]
    assert titles == ["In the backup"]


def test_a_restore_that_fails_leaves_the_database_as_it_was(
    backups: BackupService, stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored, "Still here afterwards")
    path = backups.write_backup(tmp_path / "backup.json").path
    payload = json.loads(path.read_text(encoding="utf-8"))
    # A row whose id is not a number: SQLite refuses it, and the whole
    # restore has to come back rather than leave half the records gone.
    payload["tables"]["activities"] = [
        {"id": 1, "title": "x", "occurred_on": "2026-03-11", "duration_minutes": "lots"}
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(Exception):
        backups.restore(path)

    assert stored.db.row_count("activities") == 1
    assert stored.activities.list_recent(limit=1)[0].title == "Still here afterwards"


def test_the_counts_say_what_is_stored_right_now(
    backups: BackupService, stored: DataContext
) -> None:
    _activity(stored)

    counts = backups.table_counts()

    assert counts["activities"] == 1
    assert "schema_migrations" not in counts


# ------------------------------------------------------------------- export


def test_a_table_exports_as_the_rows_it_holds(
    backups: BackupService, stored: DataContext
) -> None:
    _activity(stored)

    rows = backups.table_csv("activities").splitlines()

    assert rows[0].startswith("id,title,activity_type,occurred_on")
    assert "Evening run" in rows[1]
    assert len(rows) == 2


def test_exporting_a_table_that_does_not_exist_says_so(
    backups: BackupService,
) -> None:
    with pytest.raises(PulseError) as caught:
        backups.table_csv("dream_journal")

    assert "no 'dream_journal' table" in str(caught.value)


def test_a_backup_interrupted_half_way_leaves_no_usable_file(
    stored: DataContext, tmp_path: Path
) -> None:
    """An interrupted write must not look like a finished backup.

    The file is written beside the target as .part and only renamed once it
    is complete, so a backup that was cut short is never offered for a
    restore - a half-written one would quietly lose records.
    """
    service = BackupService(stored)
    target = tmp_path / "interrupted.json"
    half = target.with_name(target.name + ".part")
    half.write_text('{"format": "pulse-backup", "tables": {', encoding="utf-8")

    assert not target.exists()
    with pytest.raises(PulseError):
        service.read_plan(half)

    summary = service.write_backup(target)
    assert target.is_file()
    assert summary.schema_version == stored.db.schema_version
    assert service.read_plan(target).summary.schema_version == summary.schema_version
    assert not half.exists(), "the part file is renamed, not left beside it"


def test_deleting_the_records_keeps_who_you_are(
    stored: DataContext, tmp_path: Path
) -> None:
    """A deletion of the records removes what was recorded and nothing else."""
    _activity(stored)
    stored.journal.add(JournalEntry(entry_date=TODAY, body="Good run."))
    stored.profiles.save(UserProfile(display_name="Alex Carter"))
    service = BackupService(stored)

    plan = service.erase_plan("records")
    assert plan.total > 0
    assert "user_profiles" not in plan.tables
    assert "user_settings" not in plan.tables

    result = service.erase("records", folder=tmp_path)
    assert result.total == plan.total
    assert stored.db.row_count("activities") == 0
    assert stored.db.row_count("user_profiles") == 1
    assert stored.db.integrity_check() is True
    assert stored.db.schema_version == TARGET_SCHEMA_VERSION


def test_deleting_everything_leaves_a_database_that_still_works(
    stored: DataContext, tmp_path: Path
) -> None:
    _activity(stored)
    stored.profiles.save(UserProfile(display_name="Alex Carter"))
    service = BackupService(stored)

    result = service.erase("everything", folder=tmp_path)

    assert result.total > 0
    assert stored.db.row_count("user_profiles") == 0
    assert stored.db.integrity_check() is True
    assert stored.db.schema_version == TARGET_SCHEMA_VERSION
    # Still usable: a record written after the deletion is stored normally.
    _activity(stored, title="A fresh start")
    assert stored.db.row_count("activities") == 1


def test_a_deletion_can_be_put_back_from_the_copy_it_writes(
    stored: DataContext, tmp_path: Path
) -> None:
    """Nothing is lost for good: the copy written first restores all of it."""
    _activity(stored)
    stored.journal.add(JournalEntry(entry_date=TODAY, body="Good run."))
    service = BackupService(stored)
    before = service.table_counts()

    result = service.erase("records", folder=tmp_path)
    assert result.safety_copy.is_file()
    assert sum(service.table_counts().values()) < sum(before.values())

    service.restore(result.safety_copy)
    assert service.table_counts() == before


def test_an_unknown_deletion_scope_is_refused(stored: DataContext) -> None:
    service = BackupService(stored)
    with pytest.raises(PulseError):
        service.erase_plan("the lot")
