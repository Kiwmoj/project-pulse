"""Schema versioning and the migration runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse.core.errors import MigrationError
from pulse.data.database import Database
from pulse.data.migrations import (
    MIGRATIONS,
    TARGET_SCHEMA_VERSION,
    Migration,
    applied_migrations,
    migrate,
    pending_migrations,
)

EXPECTED_TABLES = {
    "user_profiles",
    "user_settings",
    "school_schedule",
    "activities",
    "workouts",
    "workout_exercises",
    "achievements",
    "journal_entries",
    "schema_migrations",
}


def test_fresh_database_reaches_the_target_version(tmp_path: Path) -> None:
    db = Database(tmp_path / "pulse.db")
    db.connect()
    try:
        assert db.schema_version == 0
        assert migrate(db) == TARGET_SCHEMA_VERSION
        assert set(db.table_names()) == EXPECTED_TABLES
    finally:
        db.close()


def test_migration_history_is_recorded(memory_db: Database) -> None:
    history = applied_migrations(memory_db)
    assert [row[0] for row in history] == [m.version for m in MIGRATIONS]
    assert history[0][1] == "initial_schema"


def test_migrating_twice_changes_nothing(memory_db: Database) -> None:
    assert migrate(memory_db) == TARGET_SCHEMA_VERSION
    assert len(applied_migrations(memory_db)) == len(MIGRATIONS)


def test_pending_migrations_filters_and_orders() -> None:
    assert pending_migrations(TARGET_SCHEMA_VERSION) == []
    assert pending_migrations(0) == list(MIGRATIONS)


def test_chain_is_applied_in_order(tmp_path: Path) -> None:
    chain = (
        Migration(1, "create", ("CREATE TABLE notes (id INTEGER PRIMARY KEY)",)),
        Migration(2, "add_column", ("ALTER TABLE notes ADD COLUMN body TEXT",)),
        Migration(3, "add_index", ("CREATE INDEX idx_notes_body ON notes (body)",)),
    )
    db = Database(tmp_path / "chain.db")
    db.connect()
    try:
        assert migrate(db, chain) == 3
        assert db.column_names("notes") == ["id", "body"]
        assert [row[0] for row in applied_migrations(db)] == [1, 2, 3]
    finally:
        db.close()


def test_partial_upgrade_only_runs_what_is_missing(tmp_path: Path) -> None:
    first = (Migration(1, "create", ("CREATE TABLE notes (id INTEGER PRIMARY KEY)",)),)
    second = first + (
        Migration(2, "add_column", ("ALTER TABLE notes ADD COLUMN body TEXT",)),
    )
    db = Database(tmp_path / "partial.db")
    db.connect()
    try:
        migrate(db, first)
        assert db.schema_version == 1
        assert migrate(db, second) == 2
        assert "body" in db.column_names("notes")
    finally:
        db.close()


def test_failing_migration_leaves_the_version_untouched(memory_db: Database) -> None:
    broken = MIGRATIONS + (Migration(99, "broken", ("THIS IS NOT SQL",)),)
    with pytest.raises(MigrationError) as info:
        migrate(memory_db, broken)
    assert memory_db.schema_version == TARGET_SCHEMA_VERSION
    assert "has not been changed" in info.value.message


def test_database_from_a_newer_build_is_refused(memory_db: Database) -> None:
    memory_db.set_schema_version(TARGET_SCHEMA_VERSION + 5)
    with pytest.raises(MigrationError) as info:
        migrate(memory_db)
    assert "newer version" in info.value.message


def test_duplicate_versions_are_rejected(memory_db: Database) -> None:
    chain = (
        Migration(1, "a", ("SELECT 1",)),
        Migration(1, "b", ("SELECT 1",)),
    )
    with pytest.raises(MigrationError):
        migrate(memory_db, chain)


def test_versions_must_start_at_one(memory_db: Database) -> None:
    with pytest.raises(MigrationError):
        migrate(memory_db, (Migration(0, "zero", ("SELECT 1",)),))


def test_empty_chain_is_rejected(memory_db: Database) -> None:
    with pytest.raises(MigrationError):
        migrate(memory_db, ())


def test_the_activities_table_carries_every_measurement(memory_db: Database) -> None:
    """Each measurement arrived in its own migration; all of them survive."""
    columns = memory_db.column_names("activities")
    assert {"distance_km", "incline_percent", "workout_id"} <= set(columns)


def test_an_older_database_keeps_its_records_through_the_chain(tmp_path: Path) -> None:
    """Upgrading must never cost the student a record they already had."""
    db = Database(tmp_path / "upgrade.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:3])
        assert db.schema_version == 3
        db.execute(
            "INSERT INTO activities (title, activity_type, occurred_on, "
            "duration_minutes, intensity) VALUES (?, ?, ?, ?, ?)",
            ("Morning run", "run", "2026-03-10", 30, "moderate"),
        )

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION
        rows = db.query_all("SELECT title, incline_percent FROM activities")
        assert [(row["title"], row["incline_percent"]) for row in rows] == [
            ("Morning run", None)
        ]
    finally:
        db.close()
