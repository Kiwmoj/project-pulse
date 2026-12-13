"""The data context: one connection, one set of repositories.

``DataContext`` is created once at start-up and handed to the services and the
main window. It is the only place that knows how a repository is wired to a
connection, which keeps construction out of the UI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pulse.config.app_config import AppConfig
from pulse.core.logging_setup import get_logger
from pulse.data.database import Database
from pulse.data.migrations import TARGET_SCHEMA_VERSION, applied_migrations, migrate
from pulse.data.repositories import (
    AchievementRepository,
    ActivityRepository,
    JournalRepository,
    AssessmentRepository,
    CheckInRepository,
    FocusSessionRepository,
    LevelMilestoneRepository,
    QuestRepository,
    QuestStepRepository,
    ScheduleRepository,
    SettingsRepository,
    UserProfileRepository,
    ExerciseRepository,
    ExerciseSetRepository,
    WorkoutExerciseRepository,
    WorkoutRepository,
    XPRepository,
)

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DatabaseInfo:
    """Facts about the live database, for the Settings page."""

    path: str
    schema_version: int
    target_schema_version: int
    size_bytes: int
    table_count: int
    migrations_applied: int
    row_counts: dict[str, int]

    @property
    def size_display(self) -> str:
        size = float(self.size_bytes)
        for unit in ("bytes", "KB", "MB"):
            if size < 1024 or unit == "MB":
                precision = 0 if unit == "bytes" else 1
                return f"{size:.{precision}f} {unit}"
            size /= 1024
        return f"{size:.1f} MB"  # pragma: no cover - unreachable

    @property
    def total_records(self) -> int:
        return sum(self.row_counts.values())


class DataContext:
    """Owns the database connection and every repository."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.profiles = UserProfileRepository(db)
        self.settings = SettingsRepository(db)
        self.schedule = ScheduleRepository(db)
        self.activities = ActivityRepository(db)
        self.workouts = WorkoutRepository(db)
        self.workout_exercises = WorkoutExerciseRepository(db)
        self.exercises = ExerciseRepository(db)
        self.exercise_sets = ExerciseSetRepository(db)
        self.achievements = AchievementRepository(db)
        self.xp = XPRepository(db)
        self.levels = LevelMilestoneRepository(db)
        self.focus = FocusSessionRepository(db)
        self.assessments = AssessmentRepository(db)
        self.checkins = CheckInRepository(db)
        self.quests = QuestRepository(db)
        self.quest_steps = QuestStepRepository(db)
        self.journal = JournalRepository(db)

    # ------------------------------------------------------------ life cycle

    @classmethod
    def open(cls, database_path: Path | str) -> "DataContext":
        """Open ``database_path``, run pending migrations, return the context."""
        db = Database(database_path)
        db.connect()
        migrate(db)
        return cls(db)

    @classmethod
    def from_config(cls, config: AppConfig) -> "DataContext":
        config.ensure_dirs()
        return cls.open(config.database_path)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "DataContext":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # --------------------------------------------------------------- reports

    def describe(self) -> DatabaseInfo:
        """Collect the storage facts shown on the Settings page."""
        tables = self.db.table_names()
        tracked = [name for name in tables if name != "schema_migrations"]
        return DatabaseInfo(
            path=str(self.db.path),
            schema_version=self.db.schema_version,
            target_schema_version=TARGET_SCHEMA_VERSION,
            size_bytes=self.db.file_size_bytes(),
            table_count=len(tables),
            migrations_applied=len(applied_migrations(self.db)),
            row_counts={name: self.db.row_count(name) for name in tracked},
        )

    def is_empty(self) -> bool:
        """True when the user has not recorded anything yet."""
        return all(
            repo.count() == 0
            for repo in (self.activities, self.schedule, self.workouts, self.journal)
        )
