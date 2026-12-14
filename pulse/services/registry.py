"""One place that builds every service and holds them together.

The window and its pages need several services, and building them one by one
at each call site is how a UI ends up owning its own wiring. The registry is
created once during start-up and passed down; a page takes the service it
needs from it and nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass

from pulse.data.context import DataContext
from pulse.services.achievement_service import AchievementService
from pulse.services.activity_service import ActivityService
from pulse.services.dashboard_service import DashboardService
from pulse.services.exam_service import ExamService
from pulse.services.analytics_service import AnalyticsService
from pulse.services.journal_service import JournalService
from pulse.services.journey_service import JourneyService
from pulse.services.backup_service import BackupService
from pulse.services.report_service import ReportService
from pulse.services.quest_service import QuestService
from pulse.services.recovery_service import RecoveryService
from pulse.services.recommendation_service import RecommendationService
from pulse.services.schedule_service import ScheduleService
from pulse.services.search_service import SearchService
from pulse.services.settings_service import SettingsService
from pulse.services.study_service import StudyService
from pulse.services.strength_service import StrengthService
from pulse.services.training_service import TrainingService
from pulse.services.treadmill_service import TreadmillService
from pulse.services.xp_service import XPService


@dataclass(frozen=True, slots=True)
class Services:
    """Every service the interface talks to, built once."""

    data: DataContext
    settings: SettingsService
    dashboard: DashboardService
    activity: ActivityService
    schedule: ScheduleService
    strength: StrengthService
    training: TrainingService
    treadmill: TreadmillService
    recommendations: RecommendationService
    search: SearchService
    xp: XPService
    achievements: AchievementService
    quests: QuestService
    study: StudyService
    exams: ExamService
    recovery: RecoveryService
    journal: JournalService
    analytics: AnalyticsService
    journey: JourneyService
    reports: ReportService
    backups: BackupService

    @classmethod
    def build(cls, data: DataContext, settings: SettingsService | None = None) -> "Services":
        """Construct the full set against one open database."""
        prefs = settings or SettingsService(data)
        schedule = ScheduleService(data)
        xp = XPService(data)
        strength = StrengthService(data)
        exams = ExamService(data)
        recovery = RecoveryService(data)
        return cls(
            data=data,
            settings=prefs,
            dashboard=DashboardService(
                data, week_start=prefs.week_start(), exams=exams, recovery=recovery
            ),
            activity=ActivityService(data),
            schedule=schedule,
            strength=strength,
            training=TrainingService(data),
            treadmill=TreadmillService(data),
            recommendations=RecommendationService(
                data, schedule, exams=exams, recovery=recovery
            ),
            search=SearchService(data),
            xp=xp,
            achievements=AchievementService(data, xp),
            quests=QuestService(data, xp),
            study=StudyService(data),
            exams=exams,
            recovery=recovery,
            journal=JournalService(data),
            analytics=AnalyticsService(data, strength),
            journey=JourneyService(data, strength),
            reports=ReportService(data),
            backups=BackupService(data),
        )
