"""Schema versioning and forward migrations.

The database carries its version in SQLite's ``user_version`` pragma.
:func:`migrate` applies every migration whose version is greater than the
current one, in order, each inside its own transaction, and records it in the
``schema_migrations`` table so the history is auditable.

Adding a schema change in a later phase means appending one :class:`Migration`
with the next version number. Existing migrations are never edited - that is
what keeps already-installed databases upgradeable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from pulse.core.errors import MigrationError
from pulse.core.logging_setup import get_logger
from pulse.data.database import Database

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Migration:
    """One forward schema change."""

    version: int
    name: str
    statements: tuple[str, ...]


_MIGRATION_HISTORY_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    applied_at  TEXT    NOT NULL DEFAULT (datetime('now'))
)
"""

_INITIAL_SCHEMA: tuple[str, ...] = (
    _MIGRATION_HISTORY_TABLE,
    # ----------------------------------------------------------- user profile
    """
    CREATE TABLE IF NOT EXISTS user_profiles (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        display_name TEXT    NOT NULL,
        grade_level  INTEGER,
        birth_year   INTEGER,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (length(trim(display_name)) > 0),
        CHECK (grade_level IS NULL OR grade_level BETWEEN 6 AND 13)
    )
    """,
    # --------------------------------------------------------- key/value prefs
    """
    CREATE TABLE IF NOT EXISTS user_settings (
        key        TEXT PRIMARY KEY,
        value      TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    # -------------------------------------------------------- school schedule
    """
    CREATE TABLE IF NOT EXISTS school_schedule (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        title       TEXT    NOT NULL,
        subject     TEXT,
        day_of_week INTEGER NOT NULL,
        start_time  TEXT    NOT NULL,
        end_time    TEXT    NOT NULL,
        location    TEXT,
        notes       TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (day_of_week BETWEEN 0 AND 6),
        CHECK (end_time > start_time)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_schedule_day ON school_schedule (day_of_week, start_time)",
    # --------------------------------------------------------------- activity
    """
    CREATE TABLE IF NOT EXISTS activities (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        title            TEXT    NOT NULL,
        activity_type    TEXT    NOT NULL,
        occurred_on      TEXT    NOT NULL,
        duration_minutes INTEGER NOT NULL DEFAULT 0,
        intensity        TEXT    NOT NULL DEFAULT 'moderate',
        notes            TEXT,
        created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (duration_minutes >= 0),
        CHECK (intensity IN ('low', 'moderate', 'high'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_activities_date ON activities (occurred_on DESC)",
    "CREATE INDEX IF NOT EXISTS idx_activities_type ON activities (activity_type)",
    # --------------------------------------------------------------- workouts
    """
    CREATE TABLE IF NOT EXISTS workouts (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        name            TEXT    NOT NULL,
        focus           TEXT    NOT NULL DEFAULT 'general',
        planned_minutes INTEGER NOT NULL DEFAULT 30,
        notes           TEXT,
        created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (planned_minutes > 0)
    )
    """,
    # ----------------------------------------------------------- achievements
    """
    CREATE TABLE IF NOT EXISTS achievements (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        code        TEXT    NOT NULL UNIQUE,
        title       TEXT    NOT NULL,
        description TEXT    NOT NULL DEFAULT '',
        category    TEXT    NOT NULL DEFAULT 'general',
        unlocked_at TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_achievements_unlocked ON achievements (unlocked_at)",
    # --------------------------------------------------------------- journal
    """
    CREATE TABLE IF NOT EXISTS journal_entries (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_date TEXT    NOT NULL,
        title      TEXT,
        body       TEXT    NOT NULL,
        mood       INTEGER,
        created_at TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (mood IS NULL OR mood BETWEEN 1 AND 5),
        CHECK (length(trim(body)) > 0)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_journal_date ON journal_entries (entry_date DESC)",
)

_ADD_DISTANCE_AND_CATEGORIES: tuple[str, ...] = (
    # Distance only makes sense for some activity types, so it stays nullable
    # rather than defaulting to a zero that would read as a real measurement.
    "ALTER TABLE activities ADD COLUMN distance_km REAL",
    # Timetable entries gain a category so the calendar can colour-code them.
    # Existing rows become 'lesson', which is what they were in practice.
    "ALTER TABLE school_schedule ADD COLUMN category TEXT NOT NULL DEFAULT 'lesson'",
    "CREATE INDEX IF NOT EXISTS idx_schedule_category ON school_schedule (category)",
)

_ADD_WORKOUT_EXERCISES: tuple[str, ...] = (
    # A plan's exercises live in their own table rather than as a blob on the
    # plan: the Training module lists, reorders and edits them individually,
    # and a blob could not be queried or validated row by row.
    #
    # ``reps`` is text because a real plan says "8-12", "to failure" or
    # "45 s" as often as it says a single number, and storing those as an
    # integer would mean either refusing them or inventing one.
    """
    CREATE TABLE IF NOT EXISTS workout_exercises (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        workout_id   INTEGER NOT NULL REFERENCES workouts (id) ON DELETE CASCADE,
        position     INTEGER NOT NULL DEFAULT 0,
        name         TEXT    NOT NULL,
        sets         INTEGER,
        reps         TEXT,
        load_note    TEXT,
        rest_seconds INTEGER,
        notes        TEXT,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (length(trim(name)) > 0),
        CHECK (position >= 0),
        CHECK (sets IS NULL OR sets > 0),
        CHECK (rest_seconds IS NULL OR rest_seconds >= 0)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workout_exercises_plan "
    "ON workout_exercises (workout_id, position)",
    # A session recorded from a plan points back at it, so the Training page
    # can show which plans were actually used from the activities themselves
    # rather than guessing from matching titles. Deleting a plan clears the
    # link instead of deleting the session: the session really happened.
    "ALTER TABLE activities ADD COLUMN workout_id INTEGER "
    "REFERENCES workouts (id) ON DELETE SET NULL",
    "CREATE INDEX IF NOT EXISTS idx_activities_workout ON activities (workout_id)",
)

#: Ordered migration chain. Append only.
_ADD_TREADMILL_INCLINE: tuple[str, ...] = (
    # Incline belongs to a treadmill session and to nothing else, so it stays
    # nullable: a walk outdoors stores no incline rather than a zero that
    # would read as "measured, and flat". SQLite cannot add a CHECK with the
    # column, so the range is enforced on the model, as distance already is.
    "ALTER TABLE activities ADD COLUMN incline_percent REAL",
)


_ADD_STRENGTH_LAB: tuple[str, ...] = (
    # The shared exercise catalogue. A plan's rows name an exercise in free
    # text today, which is fine for writing a plan but cannot be charted:
    # "Goblet squat" in one plan and in another are the same movement only by
    # coincidence of spelling. A catalogue entry is that movement, once.
    """
    CREATE TABLE IF NOT EXISTS exercises (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        name         TEXT    NOT NULL COLLATE NOCASE,
        muscle_group TEXT    NOT NULL DEFAULT 'full_body',
        equipment    TEXT,
        notes        TEXT,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (length(trim(name)) > 0),
        UNIQUE (name)
    )
    """,
    # A plan row may point at the catalogue. Nullable, and ON DELETE SET NULL,
    # because a plan written before the catalogue existed is still a plan: it
    # keeps its own name and simply has no entry behind it.
    "ALTER TABLE workout_exercises ADD COLUMN exercise_id INTEGER "
    "REFERENCES exercises (id) ON DELETE SET NULL",
    "CREATE INDEX IF NOT EXISTS idx_workout_exercises_entry "
    "ON workout_exercises (exercise_id)",
    # What was actually lifted, set by set, against the session it happened in.
    # exercise_name is kept beside the link so deleting a catalogue entry
    # clears the link without erasing the history of having done it.
    """
    CREATE TABLE IF NOT EXISTS exercise_sets (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        activity_id   INTEGER NOT NULL REFERENCES activities (id) ON DELETE CASCADE,
        exercise_id   INTEGER REFERENCES exercises (id) ON DELETE SET NULL,
        exercise_name TEXT    NOT NULL,
        position      INTEGER NOT NULL DEFAULT 0,
        set_number    INTEGER NOT NULL DEFAULT 1,
        reps          INTEGER,
        weight_kg     REAL,
        notes         TEXT,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (length(trim(exercise_name)) > 0),
        CHECK (position >= 0),
        CHECK (set_number >= 1),
        CHECK (reps IS NULL OR reps >= 0),
        CHECK (weight_kg IS NULL OR weight_kg >= 0)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_exercise_sets_activity "
    "ON exercise_sets (activity_id, position, set_number)",
    "CREATE INDEX IF NOT EXISTS idx_exercise_sets_exercise "
    "ON exercise_sets (exercise_id)",
)


_ADD_XP_ENGINE: tuple[str, ...] = (
    # The experience ledger. One row is one award, under one named rule, for
    # one thing that is actually in the database - the ``source_key`` says
    # which. That key and the rule together are unique, which is what makes an
    # award impossible to collect twice: the same session cannot pay out its
    # "session recorded" points on Monday and again on Tuesday.
    #
    # An award for a session points at it through ``activity_id`` as well, so
    # deleting the session takes its experience with it. Experience in Pulse
    # describes records the student still has, not records they once had.
    """
    CREATE TABLE IF NOT EXISTS xp_events (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        occurred_on TEXT    NOT NULL,
        rule        TEXT    NOT NULL,
        points      INTEGER NOT NULL,
        detail      TEXT    NOT NULL DEFAULT '',
        source_key  TEXT    NOT NULL,
        activity_id INTEGER REFERENCES activities (id) ON DELETE CASCADE,
        awarded_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (points > 0),
        CHECK (length(trim(rule)) > 0),
        CHECK (length(trim(source_key)) > 0),
        UNIQUE (rule, source_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_xp_events_day ON xp_events (occurred_on DESC)",
    "CREATE INDEX IF NOT EXISTS idx_xp_events_activity ON xp_events (activity_id)",
    # When each level was first reached. The level a student is on now is
    # worked out from the ledger, so this table is not a copy of it: it is the
    # record of a day, written once, when the total first crossed the mark.
    """
    CREATE TABLE IF NOT EXISTS level_milestones (
        level      INTEGER PRIMARY KEY,
        reached_on TEXT    NOT NULL,
        total_xp   INTEGER NOT NULL,
        reached_at TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (level >= 2),
        CHECK (total_xp >= 0)
    )
    """,
)

_ADD_ACHIEVEMENT_RULES: tuple[str, ...] = (
    # An achievement already had a title, a description and the time it was
    # unlocked. What it was missing was the rule that unlocks it, so the row
    # could only ever be unlocked by hand. These columns are what let the
    # collection unlock itself from the records.
    #
    # Which achievements exist is defined in code and written here on start-up,
    # the same way the experience rules are: the database keeps what happened,
    # not what the rules are this week.
    "ALTER TABLE achievements ADD COLUMN rule TEXT",
    "ALTER TABLE achievements ADD COLUMN target INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE achievements ADD COLUMN xp_reward INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE achievements ADD COLUMN position INTEGER NOT NULL DEFAULT 0",
    # The day the records say it was earned, which is not always the day Pulse
    # noticed: a database recorded before the collection existed earned its
    # achievements on the days it earned them. ``unlocked_at`` stays as the
    # moment of noticing, so neither claim is lost.
    "ALTER TABLE achievements ADD COLUMN achieved_on TEXT",
    "CREATE INDEX IF NOT EXISTS idx_achievements_rule ON achievements (rule)",
)

_ADD_QUESTS: tuple[str, ...] = (
    # A quest is something the student took on, so the row records the taking
    # on as well as the goal: when it was offered, when it was accepted, when
    # it was finished, and - just as important - when it was turned down, so
    # the same suggestion is not offered again next week.
    """
    CREATE TABLE IF NOT EXISTS quests (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        title         TEXT    NOT NULL,
        detail        TEXT    NOT NULL DEFAULT '',
        metric        TEXT    NOT NULL DEFAULT 'manual',
        target        INTEGER NOT NULL DEFAULT 1,
        activity_type TEXT,
        status        TEXT    NOT NULL DEFAULT 'offered',
        template      TEXT,
        xp_reward     INTEGER NOT NULL DEFAULT 0,
        starts_on     TEXT,
        ends_on       TEXT,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        accepted_at   TEXT,
        completed_at  TEXT,
        CHECK (length(trim(title)) > 0),
        CHECK (target >= 1),
        CHECK (xp_reward >= 0),
        CHECK (status IN ('offered', 'active', 'completed', 'declined'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_quests_status ON quests (status)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_quests_template "
    "ON quests (template) WHERE template IS NOT NULL",
    # A step, for a quest Pulse cannot count on its own. "Explore a
    # recreational sport" is not a number in the activities table, so the
    # student says when they did it and that is the record.
    """
    CREATE TABLE IF NOT EXISTS quest_progress (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        quest_id    INTEGER NOT NULL REFERENCES quests (id) ON DELETE CASCADE,
        recorded_on TEXT    NOT NULL,
        amount      INTEGER NOT NULL DEFAULT 1,
        note        TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (amount >= 1)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_quest_progress_quest "
    "ON quest_progress (quest_id, recorded_on)",
)

_ADD_FOCUS_SESSIONS: tuple[str, ...] = (
    # A focus session is written when it starts, not when it ends, and the
    # seconds are written as they accumulate. A session Pulse never saw end -
    # the laptop lid closed, the application was quit - is therefore still on
    # record for the minutes it did run, rather than vanishing.
    """
    CREATE TABLE IF NOT EXISTS focus_sessions (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        occurred_on     TEXT    NOT NULL,
        started_at      TEXT    NOT NULL,
        ended_at        TEXT,
        planned_minutes INTEGER NOT NULL,
        focus_seconds   INTEGER NOT NULL DEFAULT 0,
        break_seconds   INTEGER NOT NULL DEFAULT 0,
        subject         TEXT,
        notes           TEXT,
        status          TEXT    NOT NULL DEFAULT 'running',
        CHECK (planned_minutes >= 1),
        CHECK (focus_seconds >= 0),
        CHECK (break_seconds >= 0),
        CHECK (status IN ('running', 'finished', 'stopped', 'interrupted'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_focus_sessions_day "
    "ON focus_sessions (occurred_on)",
    "CREATE INDEX IF NOT EXISTS idx_focus_sessions_status "
    "ON focus_sessions (status)",
)

_ADD_ASSESSMENTS: tuple[str, ...] = (
    # The timetable holds what happens every week; this holds what happens
    # once - an examination, a test, a piece of coursework due in. A row here
    # never touches the timetable, and the timetable never writes here.
    """
    CREATE TABLE IF NOT EXISTS assessments (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        title         TEXT    NOT NULL,
        subject       TEXT,
        kind          TEXT    NOT NULL DEFAULT 'exam',
        due_on        TEXT    NOT NULL,
        start_time    TEXT,
        end_time      TEXT,
        location      TEXT,
        notes         TEXT,
        revision_target_minutes INTEGER NOT NULL DEFAULT 0,
        is_done       INTEGER NOT NULL DEFAULT 0,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        CHECK (length(trim(title)) > 0),
        CHECK (revision_target_minutes >= 0),
        CHECK (kind IN ('exam', 'test', 'coursework', 'homework')),
        CHECK (is_done IN (0, 1))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_assessments_due ON assessments (due_on)",
)

_ADD_CHECKINS: tuple[str, ...] = (
    # Five things the student says about their own day, and their own words
    # beside them. Each is stored exactly as given: there is no column here
    # for a score worked out from the others, because no such number would
    # mean anything medical and this application does not pretend otherwise.
    """
    CREATE TABLE IF NOT EXISTS checkins (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_date TEXT    NOT NULL UNIQUE,
        energy     INTEGER,
        sleep_quality INTEGER,
        readiness  INTEGER,
        soreness   INTEGER,
        notes      TEXT,
        created_at TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT,
        CHECK (energy IS NULL OR energy BETWEEN 1 AND 5),
        CHECK (sleep_quality IS NULL OR sleep_quality BETWEEN 1 AND 5),
        CHECK (readiness IS NULL OR readiness BETWEEN 1 AND 5),
        CHECK (soreness IS NULL OR soreness BETWEEN 1 AND 5)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_checkins_date ON checkins (entry_date)",
)

_ADD_JOURNAL_TAGS: tuple[str, ...] = (
    # Tags live in their own table rather than in a comma-separated column,
    # so that "show me everything tagged hills" is a join and not a LIKE
    # against text that might match the middle of another word.
    """
    CREATE TABLE IF NOT EXISTS journal_tags (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id INTEGER NOT NULL REFERENCES journal_entries (id) ON DELETE CASCADE,
        tag      TEXT    NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_journal_tag ON journal_tags (entry_id, tag)",
    "CREATE INDEX IF NOT EXISTS idx_journal_tag_name ON journal_tags (tag)",
    # A milestone is a journal entry the student marked as one. There is no
    # separate milestone table, because a milestone nobody wrote anything
    # about would be a date with no meaning attached.
    "ALTER TABLE journal_entries ADD COLUMN is_milestone INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE journal_entries ADD COLUMN updated_at TEXT",
    # An entry may reflect on one recorded activity. Deleting the activity
    # clears the link and keeps the writing: the reflection was the point,
    # and losing it to tidy up a row would be the application deciding what
    # the student meant.
    "ALTER TABLE journal_entries ADD COLUMN activity_id INTEGER "
    "REFERENCES activities (id) ON DELETE SET NULL",
)

MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="initial_schema", statements=_INITIAL_SCHEMA),
    Migration(
        version=2,
        name="activity_distance_and_schedule_categories",
        statements=_ADD_DISTANCE_AND_CATEGORIES,
    ),
    Migration(
        version=3,
        name="workout_exercises_and_activity_plan_link",
        statements=_ADD_WORKOUT_EXERCISES,
    ),
    Migration(
        version=4,
        name="treadmill_incline",
        statements=_ADD_TREADMILL_INCLINE,
    ),
    Migration(
        version=5,
        name="exercise_catalogue_and_logged_sets",
        statements=_ADD_STRENGTH_LAB,
    ),
    Migration(
        version=6,
        name="xp_ledger_and_level_milestones",
        statements=_ADD_XP_ENGINE,
    ),
    Migration(
        version=7,
        name="achievement_rules_and_rewards",
        statements=_ADD_ACHIEVEMENT_RULES,
    ),
    Migration(
        version=8,
        name="personal_quests_and_progress",
        statements=_ADD_QUESTS,
    ),
    Migration(
        version=9,
        name="focus_sessions",
        statements=_ADD_FOCUS_SESSIONS,
    ),
    Migration(
        version=10,
        name="assessments",
        statements=_ADD_ASSESSMENTS,
    ),
    Migration(
        version=11,
        name="daily_checkins",
        statements=_ADD_CHECKINS,
    ),
    Migration(
        version=12,
        name="journal_tags_and_milestones",
        statements=_ADD_JOURNAL_TAGS,
    ),
)

TARGET_SCHEMA_VERSION: int = MIGRATIONS[-1].version


def pending_migrations(
    current_version: int,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> list[Migration]:
    """Migrations that still need to run, in application order."""
    return sorted(
        (m for m in migrations if m.version > current_version),
        key=lambda m: m.version,
    )


def migrate(db: Database, migrations: Sequence[Migration] = MIGRATIONS) -> int:
    """Bring ``db`` up to the newest schema version and return that version.

    Raises
    ------
    MigrationError
        If the database is newer than this build, if the chain has duplicate
        or non-positive versions, or if a migration statement fails.
    """
    _validate_chain(migrations)
    target = max((m.version for m in migrations), default=0)
    current = db.schema_version

    if current > target:
        raise MigrationError(
            "This database was created by a newer version of Pulse.",
            detail=f"database schema v{current}, this build supports v{target}",
        )

    if current == target:
        logger.debug("Database schema already at version %s", current)
        return current

    db.execute(_MIGRATION_HISTORY_TABLE)

    for migration in pending_migrations(current, migrations):
        logger.info("Applying migration %s (%s)", migration.version, migration.name)
        try:
            with db.transaction():
                for statement in migration.statements:
                    db.execute(statement)
                db.execute(
                    "INSERT OR REPLACE INTO schema_migrations (version, name) VALUES (?, ?)",
                    (migration.version, migration.name),
                )
                db.set_schema_version(migration.version)
        except MigrationError:
            raise
        except Exception as exc:
            raise MigrationError(
                "Pulse could not update its database to the required version. "
                "Your existing data has not been changed.",
                detail=f"migration {migration.version} ({migration.name}): {exc}",
            ) from exc

    final = db.schema_version
    logger.info("Database schema at version %s", final)
    return final


def applied_migrations(db: Database) -> list[tuple[int, str, str]]:
    """History rows as ``(version, name, applied_at)``, oldest first."""
    if not db.table_exists("schema_migrations"):
        return []
    rows = db.query_all(
        "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
    )
    return [(int(r["version"]), str(r["name"]), str(r["applied_at"])) for r in rows]


def _validate_chain(migrations: Sequence[Migration]) -> None:
    if not migrations:
        raise MigrationError("No migrations are defined.")
    seen: set[int] = set()
    for migration in migrations:
        if migration.version < 1:
            raise MigrationError(
                "Migration versions must start at 1.",
                detail=f"{migration.name} has version {migration.version}",
            )
        if migration.version in seen:
            raise MigrationError(
                "Duplicate migration version detected.",
                detail=f"version {migration.version} appears twice",
            )
        seen.add(migration.version)
