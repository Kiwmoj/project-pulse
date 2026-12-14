"""Connection management, transactions and error wrapping."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

import pytest

from pulse.core.errors import DatabaseError
from pulse.data.database import Database


def test_connect_creates_the_file_and_parent_directory(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "pulse.db"
    db = Database(target)
    db.connect()
    try:
        assert target.is_file()
        assert db.is_connected
    finally:
        db.close()
    assert not db.is_connected


def test_connect_is_idempotent(memory_db: Database) -> None:
    assert memory_db.connect() is memory_db.connect()


def test_close_can_be_called_twice(tmp_path: Path) -> None:
    db = Database(tmp_path / "pulse.db")
    db.connect()
    db.close()
    db.close()


def test_rows_are_mappings(memory_db: Database) -> None:
    row = memory_db.query_one("SELECT 1 AS answer")
    assert row is not None
    assert row["answer"] == 1


def test_foreign_keys_are_enabled(memory_db: Database) -> None:
    assert memory_db.query_scalar("PRAGMA foreign_keys") == 1


def test_transaction_commits(memory_db: Database) -> None:
    with memory_db.transaction():
        memory_db.insert("user_settings", {"key": "a", "value": '"1"'})
    assert memory_db.row_count("user_settings") == 1


def test_transaction_rolls_back_on_error(memory_db: Database) -> None:
    with pytest.raises(RuntimeError):
        with memory_db.transaction():
            memory_db.insert("user_settings", {"key": "a", "value": '"1"'})
            raise RuntimeError("boom")
    assert memory_db.row_count("user_settings") == 0


def test_nested_transaction_rolls_back_only_the_inner_block(memory_db: Database) -> None:
    with memory_db.transaction():
        memory_db.insert("user_settings", {"key": "outer", "value": '"1"'})
        with pytest.raises(RuntimeError):
            with memory_db.transaction():
                memory_db.insert("user_settings", {"key": "inner", "value": '"2"'})
                raise RuntimeError("inner failure")
    keys = {row["key"] for row in memory_db.query_all("SELECT key FROM user_settings")}
    assert keys == {"outer"}


def test_invalid_sql_raises_a_pulse_error(memory_db: Database) -> None:
    with pytest.raises(DatabaseError) as info:
        memory_db.execute("SELECT * FROM table_that_is_not_there")
    assert "database operation failed" in info.value.message.lower()
    assert isinstance(info.value.__cause__, sqlite3.Error)


def test_insert_requires_values(memory_db: Database) -> None:
    with pytest.raises(DatabaseError):
        memory_db.insert("user_settings", {})


def test_insert_returns_the_new_row_id(memory_db: Database) -> None:
    first = memory_db.insert(
        "workouts", {"name": "A", "focus": "general", "planned_minutes": 20}
    )
    second = memory_db.insert(
        "workouts", {"name": "B", "focus": "general", "planned_minutes": 20}
    )
    assert second == first + 1


def test_check_constraints_are_enforced(memory_db: Database) -> None:
    with pytest.raises(DatabaseError):
        memory_db.insert(
            "activities",
            {
                "title": "Bad",
                "activity_type": "run",
                "occurred_on": "2026-03-11",
                "duration_minutes": -5,
                "intensity": "moderate",
            },
        )


def test_schema_version_round_trip(memory_db: Database) -> None:
    memory_db.set_schema_version(7)
    assert memory_db.schema_version == 7


def test_negative_schema_version_is_rejected(memory_db: Database) -> None:
    with pytest.raises(DatabaseError):
        memory_db.set_schema_version(-1)


def test_metadata_helpers(file_db: Database) -> None:
    assert "activities" in file_db.table_names()
    assert file_db.table_exists("journal_entries")
    assert not file_db.table_exists("nope")
    assert "duration_minutes" in file_db.column_names("activities")
    assert file_db.file_size_bytes() > 0
    assert file_db.integrity_check()


def test_memory_database_reports_no_file_size(memory_db: Database) -> None:
    assert memory_db.is_memory
    assert memory_db.file_size_bytes() == 0


def test_vacuum_is_refused_inside_a_transaction(file_db: Database) -> None:
    with file_db.transaction():
        with pytest.raises(DatabaseError):
            file_db.vacuum()


def test_context_manager_closes(tmp_path: Path) -> None:
    with Database(tmp_path / "pulse.db") as db:
        assert db.is_connected
    assert not db.is_connected


def test_the_revision_counts_writes_and_ignores_reads(memory_db) -> None:
    """The interface reads this to tell whether a drawn page is still true."""
    memory_db.execute("CREATE TABLE counter_demo (id INTEGER PRIMARY KEY, note TEXT)")
    start = memory_db.revision

    memory_db.query_all("SELECT * FROM counter_demo")
    memory_db.query_scalar("SELECT COUNT(*) FROM counter_demo")
    assert memory_db.revision == start, "reading must not look like a change"

    memory_db.insert("counter_demo", {"note": "one"})
    after_insert = memory_db.revision
    assert after_insert > start

    memory_db.execute("UPDATE counter_demo SET note = 'two' WHERE id = 1")
    assert memory_db.revision > after_insert


def test_records_survive_a_connection_that_was_never_closed(tmp_path: Path) -> None:
    """What was committed is there again after an unclean exit.

    Pulse writes with write-ahead logging on, so a session that ends without
    a tidy close - the machine loses power, the process is killed - leaves a
    -wal file beside the database. Opening it again must replay that file
    rather than lose the records it holds.
    """
    path = tmp_path / "pulse.db"
    abandoned = Database(path)
    abandoned.execute("CREATE TABLE note (id INTEGER PRIMARY KEY, body TEXT)")
    with abandoned.transaction():
        abandoned.insert("note", {"body": "written before the lights went out"})
    # No close(): the connection object is simply dropped, as it would be if
    # the process ended here.
    del abandoned

    reopened = Database(path)
    try:
        rows = reopened.query_all("SELECT body FROM note")
        assert [row["body"] for row in rows] == ["written before the lights went out"]
        assert reopened.integrity_check() is True
    finally:
        reopened.close()


def test_a_rolled_back_write_leaves_nothing_behind_on_disk(tmp_path: Path) -> None:
    """A failed write is not half-stored, even after the file is reopened."""
    path = tmp_path / "pulse.db"
    db = Database(path)
    db.execute("CREATE TABLE note (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    with contextlib.suppress(DatabaseError):
        with db.transaction():
            db.insert("note", {"body": "first"})
            db.execute("INSERT INTO note (body) VALUES (NULL)")
    db.close()

    again = Database(path)
    try:
        assert again.row_count("note") == 0
    finally:
        again.close()
