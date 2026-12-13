"""Builds the Command Center snapshot from stored data.

Everything here is derived from the database. When the database holds nothing,
the snapshot reports that honestly through its ``is_empty`` flags so the UI can
show an empty state instead of inventing numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from pulse.core.datetime_utils import (
    day_abbreviation,
    format_duration,
    format_full_date,
    iter_dates,
    today,
    trailing_window,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity, Assessment, SchoolScheduleEntry
from pulse.services.exam_service import ExamService
from pulse.services.recovery_service import RecoveryService

logger = get_logger(__name__)

#: How far back a streak is allowed to be reconstructed.
STREAK_LOOKBACK_DAYS = 120


@dataclass(frozen=True, slots=True)
class TodayOverview:
    """What today looks like right now."""

    day: date
    activity_count: int
    active_minutes: int
    classes_total: int
    classes_remaining: int
    journal_written: bool

    @property
    def is_empty(self) -> bool:
        return (
            self.activity_count == 0
            and self.classes_total == 0
            and not self.journal_written
        )


@dataclass(frozen=True, slots=True)
class DayBar:
    """One column of the weekly activity chart."""

    day: date
    label: str
    minutes: int
    is_today: bool
    sessions: int = 0

    @property
    def tooltip(self) -> str:
        """What the chart shows when this bar is hovered."""
        if not self.minutes:
            return f"{format_full_date(self.day)}\nNothing recorded"
        sessions = "session" if self.sessions == 1 else "sessions"
        return (
            f"{format_full_date(self.day)}\n"
            f"{format_duration(self.minutes)} across {self.sessions} {sessions}"
        )


@dataclass(frozen=True, slots=True)
class WeeklySummary:
    """Seven days of movement, ordered by the user's week-start preference."""

    start: date
    end: date
    bars: tuple[DayBar, ...]
    total_minutes: int
    active_days: int
    session_count: int = 0
    total_distance_km: float = 0.0

    @property
    def is_empty(self) -> bool:
        return self.total_minutes == 0

    @property
    def average_minutes(self) -> int:
        return round(self.total_minutes / 7) if self.total_minutes else 0

    @property
    def peak_minutes(self) -> int:
        return max((bar.minutes for bar in self.bars), default=0)

    @property
    def best_day(self) -> DayBar | None:
        if self.is_empty:
            return None
        return max(self.bars, key=lambda bar: bar.minutes)


@dataclass(frozen=True, slots=True)
class ProgressSummary:
    """Long-running totals shown in the personal progress section."""

    total_activities: int
    total_minutes: int
    streak_days: int
    workouts_saved: int
    journal_entries: int
    achievements_unlocked: int
    achievements_total: int

    @property
    def is_empty(self) -> bool:
        """True when the student has not put anything in yet.

        The number of achievements that *exist* is not evidence of that: the
        catalogue is part of the build, written on first start-up the same way
        the activity types are. What counts is whether any has been earned.
        """
        return (
            self.total_activities == 0
            and self.workouts_saved == 0
            and self.journal_entries == 0
            and self.achievements_unlocked == 0
        )

    @property
    def achievement_ratio(self) -> float:
        if not self.achievements_total:
            return 0.0
        return self.achievements_unlocked / self.achievements_total


@dataclass(frozen=True, slots=True)
class SchoolDay:
    """School and well-being, as the Command Center shows them.

    Every field here is read from a table. The check-in half is what the
    student said about today - never a score worked out from it - and when
    they have said nothing, this says nothing.
    """

    #: Focus minutes recorded today, and how many sessions that was.
    focus_minutes: int = 0
    focus_sessions: int = 0
    #: The nearest assessment still ahead, with its countdown in words.
    next_assessment: Assessment | None = None
    countdown: str = ""
    assessments_ahead: int = 0
    #: Today's check-in, if there is one.
    checked_in: bool = False
    checkin_summary: str = ""
    #: Set when today's own answers point at an easier day.
    lighter_day: bool = False

    @property
    def is_empty(self) -> bool:
        return not (
            self.focus_minutes
            or self.next_assessment is not None
            or self.checked_in
        )

    @property
    def focus_label(self) -> str:
        if not self.focus_minutes:
            return "No focus time recorded today"
        sessions = "session" if self.focus_sessions == 1 else "sessions"
        return (
            f"{format_duration(self.focus_minutes)} across "
            f"{self.focus_sessions} {sessions}"
        )

    @property
    def exam_label(self) -> str:
        if self.next_assessment is None:
            return "Nothing written down"
        return f"{self.next_assessment.title} - {self.countdown.lower()}"

    @property
    def checkin_label(self) -> str:
        return self.checkin_summary if self.checked_in else "Not answered yet today"


@dataclass(frozen=True, slots=True)
class DashboardSnapshot:
    """Everything the Command Center renders, read in one pass."""

    generated_at: datetime
    display_name: str
    overview: TodayOverview
    week: WeeklySummary
    upcoming: tuple[SchoolScheduleEntry, ...] = field(default_factory=tuple)
    recent: tuple[Activity, ...] = field(default_factory=tuple)
    progress: ProgressSummary = ProgressSummary(0, 0, 0, 0, 0, 0, 0)
    school: SchoolDay = SchoolDay()

    @property
    def is_first_run(self) -> bool:
        """True when nothing has been recorded anywhere yet."""
        return self.overview.is_empty and self.week.is_empty and self.progress.is_empty


class DashboardService:
    """Reads the database and assembles a :class:`DashboardSnapshot`."""

    def __init__(
        self,
        data: DataContext,
        *,
        week_start: int = 0,
        exams: ExamService | None = None,
        recovery: RecoveryService | None = None,
    ) -> None:
        self._data = data
        self._week_start = week_start
        self._exams = exams or ExamService(data)
        self._recovery = recovery or RecoveryService(data)

    @property
    def week_start(self) -> int:
        return self._week_start

    @week_start.setter
    def week_start(self, day_of_week: int) -> None:
        self._week_start = day_of_week if day_of_week in {0, 6} else 0

    # ----------------------------------------------------------------- public

    def snapshot(
        self,
        *,
        reference: date | None = None,
        now: time | None = None,
    ) -> DashboardSnapshot:
        """Read every dashboard section for ``reference`` (default: today)."""
        day = reference or today()
        clock = now or datetime.now().time()

        profile = self._data.profiles.get_active()
        snapshot = DashboardSnapshot(
            generated_at=datetime.now(),
            display_name=profile.display_name if profile else "",
            overview=self._today_overview(day, clock),
            week=self._weekly_summary(day),
            upcoming=tuple(self._data.schedule.list_upcoming_on_day(day.weekday(), clock, limit=4)),
            recent=tuple(self._data.activities.list_recent(limit=5)),
            progress=self._progress(day),
            school=self._school_day(day),
        )
        logger.debug(
            "Dashboard snapshot built (first_run=%s, week_total=%s min)",
            snapshot.is_first_run,
            snapshot.week.total_minutes,
        )
        return snapshot

    # ---------------------------------------------------------------- private

    def _school_day(self, day: date) -> SchoolDay:
        """Study, exams and the check-in, each read from its own table."""
        sessions = [
            item for item in self._data.focus.list_for_day(day) if item.focus_seconds > 0
        ]
        assessment = self._exams.next_assessment(today=day)
        card = self._exams.card(assessment.id or 0, today=day) if assessment else None
        checkin = self._recovery.for_day(day)
        return SchoolDay(
            focus_minutes=round(sum(item.focus_seconds for item in sessions) / 60),
            focus_sessions=len(sessions),
            next_assessment=assessment,
            countdown=card.countdown if card else "",
            assessments_ahead=self._data.assessments.count_upcoming(day),
            checked_in=checkin.exists,
            checkin_summary=checkin.summary if checkin.exists else "",
            lighter_day=self._recovery.lighter_day_wanted(day=day),
        )

    def _today_overview(self, day: date, clock: time) -> TodayOverview:
        activities = self._data.activities.list_for_date(day)
        schedule = self._data.schedule.list_for_day(day.weekday())
        remaining = [entry for entry in schedule if entry.end_time > clock]
        return TodayOverview(
            day=day,
            activity_count=len(activities),
            active_minutes=sum(item.duration_minutes for item in activities),
            classes_total=len(schedule),
            classes_remaining=len(remaining),
            journal_written=bool(self._data.journal.list_for_date(day)),
        )

    def _weekly_summary(self, day: date) -> WeeklySummary:
        start, end = week_bounds(day, week_start=self._week_start)
        activities = self._data.activities
        minutes = activities.minutes_by_day(start, end)
        sessions = activities.counts_by_day(start, end)
        bars = tuple(
            DayBar(
                day=current,
                label=day_abbreviation(current.weekday()),
                minutes=minutes.get(current, 0),
                is_today=current == day,
                sessions=sessions.get(current, 0),
            )
            for current in iter_dates(start, end)
        )
        return WeeklySummary(
            start=start,
            end=end,
            bars=bars,
            total_minutes=sum(bar.minutes for bar in bars),
            active_days=sum(1 for bar in bars if bar.minutes > 0),
            session_count=sum(bar.sessions for bar in bars),
            total_distance_km=activities.total_distance_between(start, end),
        )

    def _progress(self, day: date) -> ProgressSummary:
        activities = self._data.activities
        achievements = self._data.achievements
        return ProgressSummary(
            total_activities=activities.count(),
            total_minutes=self._lifetime_minutes(),
            streak_days=self._streak(day),
            workouts_saved=self._data.workouts.count(),
            journal_entries=self._data.journal.count(),
            achievements_unlocked=achievements.count_unlocked(),
            achievements_total=achievements.count(),
        )

    def _lifetime_minutes(self) -> int:
        return int(
            self._data.db.query_scalar(
                "SELECT COALESCE(SUM(duration_minutes), 0) FROM activities", default=0
            )
            or 0
        )

    def _streak(self, day: date) -> int:
        """Consecutive active days ending today or yesterday.

        Counting from yesterday keeps a streak alive during a day the student
        has not trained in yet, which is how streaks are normally understood.
        """
        start, end = trailing_window(STREAK_LOOKBACK_DAYS, reference=day)
        active = set(self._data.activities.active_dates(start, end))
        if not active:
            return 0

        cursor = day if day in active else day - timedelta(days=1)
        if cursor not in active:
            return 0

        streak = 0
        while cursor in active:
            streak += 1
            cursor -= timedelta(days=1)
        return streak
