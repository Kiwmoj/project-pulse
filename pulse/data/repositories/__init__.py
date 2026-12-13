"""Repository layer.

Each repository owns the SQL for one table and returns validated models. The UI
and services never write SQL; that keeps storage details replaceable and makes
the data layer testable without Qt.
"""

from pulse.data.repositories.achievement_repository import AchievementRepository
from pulse.data.repositories.activity_repository import ActivityRepository
from pulse.data.repositories.base import BaseRepository
from pulse.data.repositories.exercise_repository import ExerciseRepository
from pulse.data.repositories.exercise_set_repository import ExerciseSetRepository
from pulse.data.repositories.assessment_repository import AssessmentRepository
from pulse.data.repositories.checkin_repository import CheckInRepository
from pulse.data.repositories.focus_repository import FocusSessionRepository
from pulse.data.repositories.journal_repository import JournalRepository
from pulse.data.repositories.level_repository import LevelMilestoneRepository
from pulse.data.repositories.profile_repository import UserProfileRepository
from pulse.data.repositories.quest_repository import QuestRepository, QuestStepRepository
from pulse.data.repositories.schedule_repository import ScheduleRepository
from pulse.data.repositories.settings_repository import SettingsRepository
from pulse.data.repositories.workout_exercise_repository import WorkoutExerciseRepository
from pulse.data.repositories.xp_repository import XPRepository
from pulse.data.repositories.workout_repository import WorkoutRepository

__all__ = [
    "BaseRepository",
    "UserProfileRepository",
    "ScheduleRepository",
    "ActivityRepository",
    "WorkoutRepository",
    "WorkoutExerciseRepository",
    "ExerciseRepository",
    "ExerciseSetRepository",
    "AchievementRepository",
    "XPRepository",
    "AssessmentRepository",
    "CheckInRepository",
    "FocusSessionRepository",
    "LevelMilestoneRepository",
    "QuestRepository",
    "QuestStepRepository",
    "JournalRepository",
    "SettingsRepository",
]
