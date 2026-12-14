"""Services: the read/write API the UI talks to.

Services own application logic that is not storage and not presentation. They
accept and return plain values or dataclasses, never Qt objects, so they can be
tested headlessly.
"""

from pulse.services.achievement_service import (
    AchievementCard,
    AchievementService,
    Collection,
    CollectionFilter,
)
from pulse.services.activity_service import ActivityFeed, ActivityService, FeedFilter
from pulse.services.dashboard_service import DashboardService, DashboardSnapshot
from pulse.services.exam_service import (
    ExamCard,
    ExamOverview,
    ExamService,
    WorkloadDay,
)
from pulse.services.quest_service import (
    QuestBoard,
    QuestCard,
    QuestService,
)
from pulse.services.analytics_service import AnalyticsOverview, AnalyticsService
from pulse.services.journal_service import EntryCard, JournalOverview, JournalService
from pulse.services.backup_service import BackupService, BackupSummary, RestorePlan
from pulse.services.report_service import ReportService, WeeklyReport
from pulse.services.journey_service import (
    JourneyEvent,
    JourneyOverview,
    JourneyService,
    PersonalRecord,
)
from pulse.services.recommendation_service import RecommendationService, Suggestion
from pulse.services.recovery_service import (
    DayCheckIn,
    RecoveryOverview,
    RecoveryService,
)
from pulse.services.registry import Services
from pulse.services.schedule_service import ScheduleService, WeekSchedule
from pulse.services.search_service import SearchResult, SearchService
from pulse.services.settings_service import SettingKeys, SettingsService
from pulse.services.strength_service import (
    Catalogue,
    CatalogueEntry,
    CatalogueFilter,
    LoggedSession,
    Progression,
    StrengthService,
)
from pulse.services.training_service import (
    PlanFilter,
    PlanLibrary,
    TrainingPlan,
    TrainingService,
)
from pulse.services.treadmill_service import (
    TreadmillOverview,
    TreadmillService,
    TreadmillSummary,
    TrendSeries,
)
from pulse.services.xp_service import (
    LedgerEntry,
    LevelStanding,
    XPOverview,
    XPService,
)

__all__ = [
    "AchievementCard",
    "AchievementService",
    "Collection",
    "CollectionFilter",
    "ActivityFeed",
    "ActivityService",
    "PlanFilter",
    "PlanLibrary",
    "DashboardService",
    "DashboardSnapshot",
    "FeedFilter",
    "QuestBoard",
    "QuestCard",
    "QuestService",
    "AnalyticsOverview",
    "AnalyticsService",
    "DayCheckIn",
    "EntryCard",
    "JournalOverview",
    "JournalService",
    "JourneyEvent",
    "JourneyOverview",
    "JourneyService",
    "PersonalRecord",
    "BackupService",
    "BackupSummary",
    "ReportService",
    "RestorePlan",
    "WeeklyReport",
    "RecommendationService",
    "RecoveryOverview",
    "RecoveryService",
    "WorkloadDay",
    "ScheduleService",
    "SearchResult",
    "SearchService",
    "Services",
    "SettingKeys",
    "DayFocus",
    "ExamCard",
    "ExamOverview",
    "ExamService",
    "FocusEntry",
    "SettingsService",
    "StudyOverview",
    "StudyService",
    "Suggestion",
    "Catalogue",
    "CatalogueEntry",
    "CatalogueFilter",
    "LoggedSession",
    "Progression",
    "StrengthService",
    "TrainingPlan",
    "TrainingService",
    "TreadmillOverview",
    "TreadmillService",
    "TreadmillSummary",
    "TrendSeries",
    "WeekSchedule",
    "LedgerEntry",
    "LevelStanding",
    "XPOverview",
    "XPService",
]
