"""Schema versioning and the migration runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse.core.errors import DatabaseError, MigrationError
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
    "exercises",
    "exercise_sets",
    "xp_events",
    "level_milestones",
    "quests",
    "quest_progress",
    "focus_sessions",
    "assessments",
    "checkins",
    "journal_tags",
    "schema_migrations",
    # Migration 13: what has to be sent, what was deleted, and which account
    # this computer is signed in to.
    "sync_account",
    "sync_outbox",
    "sync_tombstones",
    # Migration 14: usage reports waiting to be sent.
    "telemetry_queue",
}

#: Columns migration 13 adds to every synced table. A test checking that an
#: earlier migration left stored data alone compares without them, so it keeps
#: testing what it means rather than breaking on every later column.
SYNC_COLUMNS = {"sync_uuid", "sync_updated_at"}


def without_sync_columns(rows) -> list[dict]:
    return [
        {k: v for k, v in dict(row).items() if k not in SYNC_COLUMNS} for row in rows
    ]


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


def test_the_exercise_catalogue_arrives_with_its_own_table(
    memory_db: Database,
) -> None:
    columns = set(memory_db.column_names("exercises"))
    assert {"name", "muscle_group", "equipment", "notes"} <= columns


def test_a_plan_row_can_point_at_a_catalogue_entry(memory_db: Database) -> None:
    """Migration 5 links the two without disturbing the rows already there."""
    assert "exercise_id" in memory_db.column_names("workout_exercises")


def test_logged_sets_hang_off_an_activity(memory_db: Database) -> None:
    columns = set(memory_db.column_names("exercise_sets"))
    assert {"activity_id", "exercise_name", "set_number", "reps", "weight_kg"} <= columns


def test_a_plan_written_before_the_catalogue_keeps_its_exercises(
    tmp_path: Path,
) -> None:
    """The new column is nullable, so an older plan upgrades untouched."""
    db = Database(tmp_path / "plans.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:3])
        db.execute(
            "INSERT INTO workouts (name, focus, planned_minutes) VALUES (?, ?, ?)",
            ("Full body base", "strength", 45),
        )
        db.execute(
            "INSERT INTO workout_exercises (workout_id, position, name) "
            "VALUES (?, ?, ?)",
            (1, 0, "Goblet squat"),
        )

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION
        rows = db.query_all("SELECT name, exercise_id FROM workout_exercises")
        assert [(row["name"], row["exercise_id"]) for row in rows] == [
            ("Goblet squat", None)
        ]
    finally:
        db.close()


def test_a_name_is_unique_in_the_catalogue_whatever_its_case(
    memory_db: Database,
) -> None:
    """The database enforces it too, not only the repository above it."""
    memory_db.execute("INSERT INTO exercises (name) VALUES (?)", ("Bench press",))
    with pytest.raises(DatabaseError):
        memory_db.execute("INSERT INTO exercises (name) VALUES (?)", ("bench PRESS",))


def test_removing_an_activity_removes_the_sets_logged_against_it(
    memory_db: Database,
) -> None:
    """A set belongs to its session; nothing is left pointing at a gap."""
    memory_db.execute(
        "INSERT INTO activities (title, activity_type, occurred_on, "
        "duration_minutes, intensity) VALUES (?, ?, ?, ?, ?)",
        ("Lower body", "strength", "2026-03-10", 45, "high"),
    )
    memory_db.execute(
        "INSERT INTO exercise_sets (activity_id, exercise_name, set_number, reps) "
        "VALUES (?, ?, ?, ?)",
        (1, "Goblet squat", 1, 8),
    )
    memory_db.execute("DELETE FROM activities WHERE id = 1")
    assert memory_db.query_all("SELECT id FROM exercise_sets") == []


def test_the_experience_ledger_arrives_with_its_own_table(memory_db: Database) -> None:
    columns = set(memory_db.column_names("xp_events"))
    assert {
        "id",
        "occurred_on",
        "rule",
        "points",
        "detail",
        "source_key",
        "activity_id",
        "awarded_at",
    } <= columns


def test_level_milestones_are_keyed_by_the_level(memory_db: Database) -> None:
    assert set(memory_db.column_names("level_milestones")) >= {
        "level",
        "reached_on",
        "total_xp",
        "reached_at",
    }
    memory_db.execute(
        "INSERT INTO level_milestones (level, reached_on, total_xp) VALUES (?, ?, ?)",
        (2, "2026-03-11", 150),
    )
    with pytest.raises(DatabaseError):
        memory_db.execute(
            "INSERT INTO level_milestones (level, reached_on, total_xp) VALUES (?, ?, ?)",
            (2, "2026-04-01", 150),
        )


def test_the_same_award_cannot_be_stored_twice(memory_db: Database) -> None:
    """The database refuses a repeated reward, not only the service above it."""
    memory_db.execute(
        "INSERT INTO xp_events (occurred_on, rule, points, source_key) "
        "VALUES (?, ?, ?, ?)",
        ("2026-03-11", "session_recorded", 20, "activity:1"),
    )
    with pytest.raises(DatabaseError):
        memory_db.execute(
            "INSERT INTO xp_events (occurred_on, rule, points, source_key) "
            "VALUES (?, ?, ?, ?)",
            ("2026-03-11", "session_recorded", 20, "activity:1"),
        )


def test_an_award_cannot_be_worth_nothing(memory_db: Database) -> None:
    with pytest.raises(DatabaseError):
        memory_db.execute(
            "INSERT INTO xp_events (occurred_on, rule, points, source_key) "
            "VALUES (?, ?, ?, ?)",
            ("2026-03-11", "session_recorded", 0, "activity:9"),
        )


def test_removing_an_activity_removes_the_experience_it_earned(
    memory_db: Database,
) -> None:
    memory_db.execute(
        "INSERT INTO activities (title, activity_type, occurred_on, "
        "duration_minutes, intensity) VALUES (?, ?, ?, ?, ?)",
        ("Morning run", "run", "2026-03-11", 30, "moderate"),
    )
    activity_id = int(memory_db.query_scalar("SELECT MAX(id) FROM activities", default=0))
    memory_db.execute(
        "INSERT INTO xp_events (occurred_on, rule, points, source_key, activity_id) "
        "VALUES (?, ?, ?, ?, ?)",
        ("2026-03-11", "session_recorded", 20, f"activity:{activity_id}", activity_id),
    )

    memory_db.execute("DELETE FROM activities WHERE id = ?", (activity_id,))

    assert memory_db.row_count("xp_events") == 0


def test_a_database_recorded_before_the_ledger_upgrades_untouched(
    tmp_path: Path,
) -> None:
    """Experience arrives later; the records it is worked out from do not move."""
    db = Database(tmp_path / "pre-xp.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:5])
        db.execute(
            "INSERT INTO activities (title, activity_type, occurred_on, "
            "duration_minutes, intensity) VALUES (?, ?, ?, ?, ?)",
            ("Morning run", "run", "2026-03-11", 30, "moderate"),
        )

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        rows = db.query_all("SELECT title, duration_minutes FROM activities")
        assert [(row["title"], row["duration_minutes"]) for row in rows] == [
            ("Morning run", 30)
        ]
        assert db.row_count("xp_events") == 0
    finally:
        db.close()


def test_achievement_rules_arrive_without_disturbing_what_was_earned(
    tmp_path: Path,
) -> None:
    """A row unlocked before the rules existed keeps its unlock."""
    db = Database(tmp_path / "pre-rules.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:6])
        db.execute(
            "INSERT INTO achievements (code, title, description, category, unlocked_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("first_steps", "First Steps", "Log your first activity.", "movement",
             "2026-03-11T08:00:00"),
        )

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        row = db.query_one("SELECT * FROM achievements WHERE code = 'first_steps'")
        assert row is not None
        assert row["unlocked_at"] == "2026-03-11T08:00:00"
        assert row["rule"] is None
        assert row["target"] == 1
        assert row["xp_reward"] == 0
        assert row["achieved_on"] is None
    finally:
        db.close()


def test_quests_arrive_with_their_own_tables(tmp_path: Path) -> None:
    db = Database(tmp_path / "quests.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:7])
        assert "quests" not in db.table_names()

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        assert {"quests", "quest_progress"} <= set(db.table_names())
        db.execute(
            "INSERT INTO quests (title, metric, target, template) VALUES (?, ?, ?, ?)",
            ("Three sessions", "sessions", 3, "three_sessions"),
        )
        row = db.query_one("SELECT * FROM quests WHERE title = 'Three sessions'")
        assert row is not None
        assert row["status"] == "offered"
        assert row["xp_reward"] == 0
        assert row["created_at"]
    finally:
        db.close()


def test_a_suggestion_cannot_be_offered_twice(tmp_path: Path) -> None:
    """The unique index is what stops a declined quest coming back."""
    db = Database(tmp_path / "once.db")
    db.connect()
    try:
        migrate(db)
        db.execute(
            "INSERT INTO quests (title, template, status) VALUES (?, ?, ?)",
            ("Three sessions", "three_sessions", "declined"),
        )

        with pytest.raises(DatabaseError, match="UNIQUE constraint failed"):
            db.execute(
                "INSERT INTO quests (title, template) VALUES (?, ?)",
                ("Three sessions again", "three_sessions"),
            )

        # A quest nobody suggested carries no template, and any number may exist.
        for index in range(3):
            db.execute("INSERT INTO quests (title) VALUES (?)", (f"Mine {index}",))
        assert db.row_count("quests") == 4
    finally:
        db.close()


def test_quest_steps_go_when_the_quest_goes(tmp_path: Path) -> None:
    db = Database(tmp_path / "cascade.db")
    db.connect()
    try:
        migrate(db)
        quest_id = db.insert("quests", {"title": "Play badminton", "metric": "manual"})
        db.insert(
            "quest_progress",
            {"quest_id": quest_id, "recorded_on": "2026-03-11", "amount": 1},
        )

        db.execute("DELETE FROM quests WHERE id = ?", (quest_id,))

        assert db.row_count("quest_progress") == 0
    finally:
        db.close()


def test_focus_sessions_arrive_with_their_table(tmp_path: Path) -> None:
    db = Database(tmp_path / "focus.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:8])
        assert "focus_sessions" not in db.table_names()

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        assert "focus_sessions" in db.table_names()
        db.execute(
            "INSERT INTO focus_sessions (occurred_on, started_at, planned_minutes) "
            "VALUES (?, ?, ?)",
            ("2026-03-11", "2026-03-11T16:00:00", 25),
        )
        row = db.query_one("SELECT * FROM focus_sessions")
        assert row is not None
        assert row["status"] == "running"
        assert row["focus_seconds"] == 0
        assert row["ended_at"] is None
    finally:
        db.close()


def test_a_focus_session_cannot_hold_an_impossible_clock(tmp_path: Path) -> None:
    """Negative seconds and unknown statuses are refused by the schema."""
    db = Database(tmp_path / "focus-checks.db")
    db.connect()
    try:
        migrate(db)
        with pytest.raises(DatabaseError):
            db.execute(
                "INSERT INTO focus_sessions "
                "(occurred_on, started_at, planned_minutes, focus_seconds) "
                "VALUES (?, ?, ?, ?)",
                ("2026-03-11", "2026-03-11T16:00:00", 25, -1),
            )
        with pytest.raises(DatabaseError):
            db.execute(
                "INSERT INTO focus_sessions "
                "(occurred_on, started_at, planned_minutes, status) VALUES (?, ?, ?, ?)",
                ("2026-03-11", "2026-03-11T16:00:00", 25, "paused-forever"),
            )
    finally:
        db.close()


def test_assessments_arrive_without_touching_the_timetable(tmp_path: Path) -> None:
    db = Database(tmp_path / "exams.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:9])
        db.execute(
            "INSERT INTO school_schedule (title, day_of_week, start_time, end_time) "
            "VALUES (?, ?, ?, ?)",
            ("Double maths", 0, "09:00", "10:30"),
        )
        before = db.query_all("SELECT * FROM school_schedule")

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        assert "assessments" in db.table_names()
        assert without_sync_columns(
            db.query_all("SELECT * FROM school_schedule")
        ) == without_sync_columns(before)
        db.execute(
            "INSERT INTO assessments (title, due_on) VALUES (?, ?)",
            ("Physics paper 2", "2026-05-18"),
        )
        row = db.query_one("SELECT * FROM assessments")
        assert row is not None
        assert row["kind"] == "exam"
        assert row["is_done"] == 0
        assert row["revision_target_minutes"] == 0
    finally:
        db.close()


def test_an_assessment_of_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    db = Database(tmp_path / "exam-kinds.db")
    db.connect()
    try:
        migrate(db)
        with pytest.raises(DatabaseError):
            db.execute(
                "INSERT INTO assessments (title, due_on, kind) VALUES (?, ?, ?)",
                ("Physics paper 2", "2026-05-18", "viva"),
            )
    finally:
        db.close()


def test_a_day_can_hold_only_one_check_in(tmp_path: Path) -> None:
    db = Database(tmp_path / "checkins.db")
    db.connect()
    try:
        migrate(db)
        db.execute(
            "INSERT INTO checkins (entry_date, energy) VALUES (?, ?)", ("2026-03-11", 3)
        )
        with pytest.raises(DatabaseError, match="UNIQUE constraint failed"):
            db.execute(
                "INSERT INTO checkins (entry_date, energy) VALUES (?, ?)",
                ("2026-03-11", 4),
            )
    finally:
        db.close()


def test_a_rating_outside_the_scale_is_refused_by_the_schema(tmp_path: Path) -> None:
    """The scale is one to five, and the database says so too."""
    db = Database(tmp_path / "checkin-scale.db")
    db.connect()
    try:
        migrate(db)
        for column in ("energy", "sleep_quality", "readiness", "soreness"):
            with pytest.raises(DatabaseError):
                db.execute(
                    f"INSERT INTO checkins (entry_date, {column}) VALUES (?, ?)",  # noqa: S608
                    (f"2026-04-{column[:2]}", 6),
                )
    finally:
        db.close()


def test_check_ins_arrive_without_touching_what_was_already_stored(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "upgrade-11.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:10])
        db.execute(
            "INSERT INTO assessments (title, due_on) VALUES (?, ?)",
            ("Physics paper 2", "2026-05-18"),
        )
        before = db.query_all("SELECT * FROM assessments")

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        assert "checkins" in db.table_names()
        assert without_sync_columns(
            db.query_all("SELECT * FROM assessments")
        ) == without_sync_columns(before)
    finally:
        db.close()


def test_tags_and_milestones_reach_journals_that_already_exist(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "journal-upgrade.db")
    db.connect()
    try:
        migrate(db, MIGRATIONS[:11])
        db.execute(
            "INSERT INTO journal_entries (entry_date, title, body, mood) "
            "VALUES (?, ?, ?, ?)",
            ("2026-03-11", "Back on track", "Short run before school.", 4),
        )

        assert migrate(db, MIGRATIONS) == TARGET_SCHEMA_VERSION

        row = db.query_one("SELECT * FROM journal_entries")
        assert row is not None
        assert row["body"] == "Short run before school."
        assert row["is_milestone"] == 0
        assert row["activity_id"] is None
        assert "journal_tags" in db.table_names()
    finally:
        db.close()


def test_a_tag_cannot_be_put_on_the_same_entry_twice(tmp_path: Path) -> None:
    db = Database(tmp_path / "journal-tags.db")
    db.connect()
    try:
        migrate(db)
        db.execute(
            "INSERT INTO journal_entries (entry_date, body) VALUES (?, ?)",
            ("2026-03-11", "Short run."),
        )
        db.execute("INSERT INTO journal_tags (entry_id, tag) VALUES (?, ?)", (1, "run"))
        with pytest.raises(DatabaseError, match="UNIQUE constraint failed"):
            db.execute(
                "INSERT INTO journal_tags (entry_id, tag) VALUES (?, ?)", (1, "run")
            )
    finally:
        db.close()
