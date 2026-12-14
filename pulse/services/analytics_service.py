"""Analytics: the patterns in what was actually recorded.

Three rules run through this module, and they are the reason it is as plain
as it is.

**Every number is counted, never estimated.** A week with nothing in it is a
week with nothing in it: it draws as an empty slot, not as a gap in the line
or a value carried over from the week before. Nothing here fills a hole to
make a chart look continuous.

**Nothing is compared with anybody else.** There is no percentile, no rank
and no "average student". The only comparison Pulse makes is between a
student and their own earlier weeks, and it says which weeks it used.

**A chart with nothing behind it is not drawn.** Where there are no records
the page says so in words rather than showing an axis with no marks on it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Sequence

from pulse.core.datetime_utils import (
    MONTH_NAMES,
    day_abbreviation,
    format_duration,
    format_short_date,
    today as today_date,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.catalog import ACTIVITY_TYPES, activity_type
from pulse.services.strength_service import Progression, StrengthService
# The chart speaks this shape already, and a second identical dataclass would
# be two places to keep in step.
from pulse.services.treadmill_service import Grain, TrendPoint, TrendSeries

logger = get_logger(__name__)

#: How much history each grain covers.
DEFAULT_WEEKS: Final[int] = 12
DEFAULT_MONTHS: Final[int] = 12
#: The window the distribution and frequency sections describe.
DEFAULT_WINDOW_DAYS: Final[int] = 90
#: How many movements the strength section charts.
MAX_PROGRESSIONS: Final[int] = 3
#: How many entries the milestone list carries.
MAX_MILESTONES: Final[int] = 12

WEEKS: Final[str] = "week"
MONTHS: Final[str] = "month"
GRAIN_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    (f"{DEFAULT_WEEKS} weeks", WEEKS),
    (f"{DEFAULT_MONTHS} months", MONTHS),
)

#: The types the distance history charts, in the order it shows them.
DISTANCE_TYPES: Final[tuple[str, ...]] = ("walk", "cycle", "run")


@dataclass(frozen=True, slots=True)
class TypeShare:
    """How much of the window one activity type accounts for."""

    key: str
    label: str
    sessions: int
    minutes: int
    distance_km: float
    fraction: float

    @property
    def percent_label(self) -> str:
        return f"{round(self.fraction * 100)}%"

    @property
    def detail(self) -> str:
        times = "session" if self.sessions == 1 else "sessions"
        parts = [f"{self.sessions} {times}", format_duration(self.minutes)]
        if self.distance_km:
            parts.append(f"{self.distance_km:g} km")
        return ", ".join(parts)


@dataclass(frozen=True, slots=True)
class DayOfWeek:
    """What a given weekday usually holds, across the window."""

    weekday: int
    label: str
    sessions: int
    minutes: int

    @property
    def is_empty(self) -> bool:
        return self.sessions == 0


@dataclass(frozen=True, slots=True)
class Frequency:
    """Activity frequency, by weekday and per week."""

    days: tuple[DayOfWeek, ...]
    window_days: int
    total_sessions: int
    active_days: int

    @property
    def is_empty(self) -> bool:
        return self.total_sessions == 0

    @property
    def per_week(self) -> float:
        weeks = max(1.0, self.window_days / 7)
        return round(self.total_sessions / weeks, 1)

    @property
    def busiest(self) -> DayOfWeek | None:
        best = max(self.days, key=lambda day: (day.sessions, day.minutes), default=None)
        return best if best and best.sessions else None

    @property
    def summary(self) -> str:
        if self.is_empty:
            return "Nothing recorded in this window"
        days = "day" if self.active_days == 1 else "days"
        line = (
            f"{self.total_sessions} sessions on {self.active_days} {days}, "
            f"about {self.per_week} a week"
        )
        busiest = self.busiest
        return f"{line} - most often a {busiest.label}" if busiest else line


@dataclass(frozen=True, slots=True)
class Milestone:
    """One dated thing worth remembering, and where it came from."""

    day: date
    title: str
    detail: str
    kind: str

    @property
    def when_label(self) -> str:
        return format_short_date(self.day)


@dataclass(frozen=True, slots=True)
class AnalyticsOverview:
    """Everything the Analytics page prints, read in one pass."""

    grain: Grain
    movement: TrendSeries
    study: TrendSeries
    training: TrendSeries
    distance: TrendSeries
    distribution: tuple[TypeShare, ...] = ()
    frequency: Frequency = Frequency((), DEFAULT_WINDOW_DAYS, 0, 0)
    progressions: tuple[Progression, ...] = ()
    milestones: tuple[Milestone, ...] = ()
    window_days: int = DEFAULT_WINDOW_DAYS

    @property
    def has_movement(self) -> bool:
        return not self.movement.is_empty

    @property
    def has_study(self) -> bool:
        return not self.study.is_empty

    @property
    def has_training(self) -> bool:
        return not self.training.is_empty

    @property
    def is_empty(self) -> bool:
        """True when there is nothing anywhere to chart."""
        return not (
            self.has_movement
            or self.has_study
            or self.has_training
            or self.milestones
        )


class AnalyticsService:
    """Aggregates the stored records into the series the charts draw."""

    def __init__(self, data: DataContext, strength: StrengthService | None = None) -> None:
        self._data = data
        self._strength = strength or StrengthService(data)

    # ------------------------------------------------------------ the trends

    def movement(
        self, *, grain: Grain = WEEKS, today: date | None = None
    ) -> TrendSeries:
        """Recorded activity, a week or a month at a time."""
        day = today or today_date()
        points = []
        for start, end, label in _periods(grain, day):
            activities = self._data.activities.list_between(start, end)
            points.append(
                TrendPoint(
                    label=label,
                    start=start,
                    end=end,
                    sessions=len(activities),
                    minutes=sum(item.duration_minutes for item in activities),
                    distance_km=round(
                        sum(item.distance_km or 0.0 for item in activities), 2
                    ),
                )
            )
        return TrendSeries(grain=grain, points=tuple(points))

    def distance_history(
        self,
        *,
        grain: Grain = WEEKS,
        types: Sequence[str] = DISTANCE_TYPES,
        today: date | None = None,
    ) -> TrendSeries:
        """Walking, cycling and running, which are the ones with a distance."""
        day = today or today_date()
        wanted = set(types)
        points = []
        for start, end, label in _periods(grain, day):
            activities = [
                item
                for item in self._data.activities.list_between(start, end)
                if item.activity_type in wanted
            ]
            points.append(
                TrendPoint(
                    label=label,
                    start=start,
                    end=end,
                    sessions=len(activities),
                    minutes=sum(item.duration_minutes for item in activities),
                    distance_km=round(
                        sum(item.distance_km or 0.0 for item in activities), 2
                    ),
                )
            )
        return TrendSeries(grain=grain, points=tuple(points))

    def training_history(
        self, *, grain: Grain = WEEKS, today: date | None = None
    ) -> TrendSeries:
        """Strength sessions: how many, how long, from the logged sets."""
        day = today or today_date()
        points = []
        for start, end, label in _periods(grain, day):
            sessions = [
                item
                for item in self._data.activities.list_between(start, end)
                if item.activity_type == "strength"
            ]
            points.append(
                TrendPoint(
                    label=label,
                    start=start,
                    end=end,
                    sessions=len(sessions),
                    minutes=sum(item.duration_minutes for item in sessions),
                    distance_km=0.0,
                )
            )
        return TrendSeries(grain=grain, points=tuple(points))

    def study_history(
        self, *, grain: Grain = WEEKS, today: date | None = None
    ) -> TrendSeries:
        """Focus time, from the sessions the clock actually recorded."""
        day = today or today_date()
        points = []
        for start, end, label in _periods(grain, day):
            sessions = [
                item
                for item in self._data.focus.list_between(start, end)
                if item.focus_seconds > 0
            ]
            points.append(
                TrendPoint(
                    label=label,
                    start=start,
                    end=end,
                    sessions=len(sessions),
                    minutes=round(sum(item.focus_seconds for item in sessions) / 60),
                    distance_km=0.0,
                )
            )
        return TrendSeries(grain=grain, points=tuple(points))

    # ------------------------------------------------- distribution and days

    def distribution(
        self, *, window_days: int = DEFAULT_WINDOW_DAYS, today: date | None = None
    ) -> tuple[TypeShare, ...]:
        """Which activity types the window was made of, largest first."""
        end = today or today_date()
        start = end - timedelta(days=window_days - 1)
        activities = self._data.activities.list_between(start, end)
        if not activities:
            return ()

        totals: dict[str, list[float]] = {}
        for item in activities:
            row = totals.setdefault(item.activity_type, [0, 0, 0.0])
            row[0] += 1
            row[1] += item.duration_minutes
            row[2] += item.distance_km or 0.0

        overall = sum(row[1] for row in totals.values())
        shares = [
            TypeShare(
                key=key,
                label=activity_type(key).label,
                sessions=int(row[0]),
                minutes=int(row[1]),
                distance_km=round(row[2], 2),
                fraction=(row[1] / overall) if overall else 0.0,
            )
            for key, row in totals.items()
        ]
        shares.sort(key=lambda share: (-share.minutes, share.label))
        return tuple(shares)

    def frequency(
        self, *, window_days: int = DEFAULT_WINDOW_DAYS, today: date | None = None
    ) -> Frequency:
        """How often, and on which days of the week."""
        end = today or today_date()
        start = end - timedelta(days=window_days - 1)
        activities = self._data.activities.list_between(start, end)

        sessions = [0] * 7
        minutes = [0] * 7
        for item in activities:
            index = item.occurred_on.weekday()
            sessions[index] += 1
            minutes[index] += item.duration_minutes

        return Frequency(
            days=tuple(
                DayOfWeek(
                    weekday=index,
                    label=day_abbreviation(index),
                    sessions=sessions[index],
                    minutes=minutes[index],
                )
                for index in range(7)
            ),
            window_days=window_days,
            total_sessions=len(activities),
            active_days=len({item.occurred_on for item in activities}),
        )

    # ------------------------------------------------------------- strength

    def progressions(self, *, limit: int = MAX_PROGRESSIONS) -> tuple[Progression, ...]:
        """The movements with the most logged sets, charted one by one."""
        counts = self._data.exercise_sets.counts_by_exercise()
        ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        found = []
        for exercise_id, _count in ranked[: max(0, limit)]:
            progression = self._strength.progression(exercise_id)
            if progression is not None and not progression.is_empty:
                found.append(progression)
        return tuple(found)

    # ------------------------------------------------------------ milestones

    def milestones(self, *, limit: int = MAX_MILESTONES) -> tuple[Milestone, ...]:
        """Dated things worth remembering, newest first.

        Three sources, each named on the entry it produced: milestones the
        student marked in the journal, levels they reached, and achievements
        they unlocked. Nothing is invented to pad the list.
        """
        found: list[Milestone] = []

        for entry in self._data.journal.list_milestones():
            found.append(
                Milestone(
                    day=entry.entry_date,
                    title=entry.heading,
                    detail="Marked in your journal",
                    kind="journal",
                )
            )

        for milestone in self._data.levels.list_all():
            found.append(
                Milestone(
                    day=milestone.reached_on,
                    title=f"Reached level {milestone.level}",
                    detail=f"{milestone.total_xp} XP by then",
                    kind="level",
                )
            )

        for achievement in self._data.achievements.list_unlocked():
            if achievement.achieved_on is None:
                continue
            found.append(
                Milestone(
                    day=achievement.achieved_on,
                    title=achievement.title,
                    detail="Achievement earned",
                    kind="achievement",
                )
            )

        found.sort(key=lambda item: (item.day, item.title), reverse=True)
        return tuple(found[: max(0, limit)])

    # -------------------------------------------------------------- overview

    def overview(
        self, *, grain: Grain = WEEKS, today: date | None = None
    ) -> AnalyticsOverview:
        day = today or today_date()
        overview = AnalyticsOverview(
            grain=grain,
            movement=self.movement(grain=grain, today=day),
            study=self.study_history(grain=grain, today=day),
            training=self.training_history(grain=grain, today=day),
            distance=self.distance_history(grain=grain, today=day),
            distribution=self.distribution(today=day),
            frequency=self.frequency(today=day),
            progressions=self.progressions(),
            milestones=self.milestones(),
        )
        logger.debug(
            "Analytics read (%s): movement=%s study=%s",
            grain,
            overview.movement.total_minutes,
            overview.study.total_minutes,
        )
        return overview


# ----------------------------------------------------------------- periods


def _periods(grain: Grain, today: date) -> list[tuple[date, date, str]]:
    """The consecutive windows a trend covers, oldest first."""
    if grain == MONTHS:
        return _months(today, DEFAULT_MONTHS)
    return _weeks(today, DEFAULT_WEEKS)


def _weeks(today: date, count: int) -> list[tuple[date, date, str]]:
    start_of_week, _end = week_bounds(today, week_start=0)
    out = []
    for offset in range(count - 1, -1, -1):
        start = start_of_week - timedelta(weeks=offset)
        end = start + timedelta(days=6)
        out.append((start, end, format_short_date(start)))
    return out


def _months(today: date, count: int) -> list[tuple[date, date, str]]:
    out = []
    year, month = today.year, today.month
    for offset in range(count - 1, -1, -1):
        total = year * 12 + (month - 1) - offset
        this_year, this_month = divmod(total, 12)
        start = date(this_year, this_month + 1, 1)
        end = _end_of_month(start)
        out.append((start, end, _month_label(start)))
    return out


def _month_label(start: date) -> str:
    """``Mar`` inside one year, ``Mar 25`` when the trend crosses a new year."""
    name = MONTH_NAMES[start.month - 1][:3]
    return name if start.month != 1 else f"{name} {start.year % 100:02d}"


def _end_of_month(start: date) -> date:
    if start.month == 12:
        return date(start.year, 12, 31)
    return date(start.year, start.month + 1, 1) - timedelta(days=1)


ACTIVITY_TYPE_KEYS: Final[tuple[str, ...]] = tuple(info.key for info in ACTIVITY_TYPES)
