"""Treadmill sessions: what was run, and what came of it.

A treadmill session is an :class:`~pulse.data.models.Activity` like any other,
so it lands in the feed, the search and the weekly chart with everything else.
This service only reads those records back with a treadmill's vocabulary -
average speed and gradient, which no other activity type reports.

Nothing here estimates. Every figure is divided out of recorded minutes,
kilometres and gradients; a personal best is only offered once a session has
actually set one, and a trend point for a week with nothing in it is empty
rather than zero-filled to make a line look continuous.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Literal

from pulse.core.datetime_utils import (
    format_duration,
    today as today_date,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity

logger = get_logger(__name__)

#: The activity type this service reads. One place, so a rename cannot drift.
TREADMILL_TYPE: Final[str] = "treadmill"

Grain = Literal["week", "month"]

#: How much history each trend covers by default.
DEFAULT_WEEKS: Final[int] = 8
DEFAULT_MONTHS: Final[int] = 6
#: How many sessions the overview carries for the history list.
DEFAULT_RECENT: Final[int] = 12


@dataclass(frozen=True, slots=True)
class TrendPoint:
    """One week or month of treadmill work."""

    label: str
    start: date
    end: date
    sessions: int
    minutes: int
    distance_km: float

    @property
    def is_empty(self) -> bool:
        return self.sessions == 0

    @property
    def tooltip(self) -> str:
        """What this period actually held, in words."""
        if self.is_empty:
            return f"{self.label}: nothing recorded"
        times = "session" if self.sessions == 1 else "sessions"
        parts = [f"{self.sessions} {times}", format_duration(self.minutes)]
        if self.distance_km:
            parts.append(f"{self.distance_km:g} km")
        return f"{self.label}: " + ", ".join(parts)


@dataclass(frozen=True, slots=True)
class TrendSeries:
    """A run of consecutive periods, oldest first."""

    grain: Grain
    points: tuple[TrendPoint, ...]

    @property
    def is_empty(self) -> bool:
        """True when not one period in the range holds a session."""
        return all(point.is_empty for point in self.points)

    @property
    def peak_minutes(self) -> int:
        return max((point.minutes for point in self.points), default=0)

    @property
    def total_minutes(self) -> int:
        return sum(point.minutes for point in self.points)

    @property
    def total_distance_km(self) -> float:
        return round(sum(point.distance_km for point in self.points), 2)

    @property
    def active_periods(self) -> int:
        return sum(1 for point in self.points if not point.is_empty)


@dataclass(frozen=True, slots=True)
class TreadmillRecord:
    """A personal best, and the session that set it."""

    key: str
    label: str
    value: str
    occurred_on: date
    activity_id: int | None


@dataclass(frozen=True, slots=True)
class TreadmillSummary:
    """Everything recorded on the treadmill, added up."""

    sessions: int
    total_minutes: int
    total_distance_km: float
    last_used: date | None

    @property
    def has_records(self) -> bool:
        return self.sessions > 0

    @property
    def average_speed_kmh(self) -> float | None:
        """Speed over every session together, not a mean of means.

        ``None`` when there is no distance or no time to divide, rather than
        a zero that would read as "measured, and standing still".
        """
        if not self.total_distance_km or self.total_minutes <= 0:
            return None
        return self.total_distance_km / (self.total_minutes / 60)

    @property
    def average_session_minutes(self) -> int:
        if not self.sessions:
            return 0
        return round(self.total_minutes / self.sessions)


@dataclass(frozen=True, slots=True)
class TreadmillOverview:
    """What the treadmill section draws, read in one pass."""

    summary: TreadmillSummary
    records: tuple[TreadmillRecord, ...]
    weekly: TrendSeries
    monthly: TrendSeries
    recent: tuple[Activity, ...]

    @property
    def has_records(self) -> bool:
        return self.summary.has_records


class TreadmillService:
    """Reads treadmill sessions back as a treadmill reports them."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # -------------------------------------------------------------- reading

    def sessions(self, limit: int | None = None) -> tuple[Activity, ...]:
        """Treadmill sessions, newest first."""
        return tuple(
            self._data.activities.list_filtered(
                types=[TREADMILL_TYPE], sort="newest", limit=limit
            )
        )

    def overview(
        self,
        *,
        reference: date | None = None,
        weeks: int = DEFAULT_WEEKS,
        months: int = DEFAULT_MONTHS,
        recent: int = DEFAULT_RECENT,
        week_start: int = 0,
    ) -> TreadmillOverview:
        """Everything the section needs, from one read of the sessions."""
        day = reference or today_date()
        all_sessions = self.sessions()
        return TreadmillOverview(
            summary=_summarise(all_sessions),
            records=_records(all_sessions),
            weekly=_weekly_series(all_sessions, day, weeks, week_start),
            monthly=_monthly_series(all_sessions, day, months),
            recent=all_sessions[:recent],
        )

    def summary(self) -> TreadmillSummary:
        return _summarise(self.sessions())

    def records(self) -> tuple[TreadmillRecord, ...]:
        return _records(self.sessions())

    def series(
        self,
        grain: Grain,
        *,
        reference: date | None = None,
        periods: int | None = None,
        week_start: int = 0,
    ) -> TrendSeries:
        """One trend on its own, for a caller that does not need the rest."""
        day = reference or today_date()
        sessions = self.sessions()
        if grain == "month":
            return _monthly_series(sessions, day, periods or DEFAULT_MONTHS)
        return _weekly_series(sessions, day, periods or DEFAULT_WEEKS, week_start)


# ------------------------------------------------------------------ totalling


def _summarise(sessions: tuple[Activity, ...]) -> TreadmillSummary:
    if not sessions:
        return TreadmillSummary(
            sessions=0, total_minutes=0, total_distance_km=0.0, last_used=None
        )
    return TreadmillSummary(
        sessions=len(sessions),
        total_minutes=sum(session.duration_minutes for session in sessions),
        total_distance_km=round(
            sum(session.distance_km or 0.0 for session in sessions), 2
        ),
        last_used=max(session.occurred_on for session in sessions),
    )


def _records(sessions: tuple[Activity, ...]) -> tuple[TreadmillRecord, ...]:
    """The bests that sessions actually set.

    A measurement nobody took sets no record, so a library with no distance
    on it offers no furthest run rather than a nought-kilometre one.
    """
    if not sessions:
        return ()

    records: list[TreadmillRecord] = []

    longest = max(sessions, key=lambda s: (s.duration_minutes, s.occurred_on))
    if longest.duration_minutes > 0:
        records.append(
            TreadmillRecord(
                key="duration",
                label="Longest session",
                value=format_duration(longest.duration_minutes),
                occurred_on=longest.occurred_on,
                activity_id=longest.id,
            )
        )

    measured = [session for session in sessions if session.distance_km]
    if measured:
        furthest = max(measured, key=lambda s: (s.distance_km or 0.0, s.occurred_on))
        records.append(
            TreadmillRecord(
                key="distance",
                label="Furthest",
                value=f"{furthest.distance_km:g} km",
                occurred_on=furthest.occurred_on,
                activity_id=furthest.id,
            )
        )

    paced = [
        session for session in measured if session.average_speed_kmh is not None
    ]
    if paced:
        fastest = max(paced, key=lambda s: (s.average_speed_kmh or 0.0, s.occurred_on))
        records.append(
            TreadmillRecord(
                key="speed",
                label="Fastest average",
                value=f"{fastest.average_speed_kmh:.1f} km/h",
                occurred_on=fastest.occurred_on,
                activity_id=fastest.id,
            )
        )

    climbed = [session for session in sessions if session.incline_percent]
    if climbed:
        steepest = max(
            climbed, key=lambda s: (s.incline_percent or 0.0, s.occurred_on)
        )
        records.append(
            TreadmillRecord(
                key="incline",
                label="Steepest",
                value=f"{steepest.incline_percent:g}%",
                occurred_on=steepest.occurred_on,
                activity_id=steepest.id,
            )
        )

    return tuple(records)


# -------------------------------------------------------------------- trends


def _bucket(
    sessions: tuple[Activity, ...], start: date, end: date
) -> tuple[int, int, float]:
    """``(sessions, minutes, kilometres)`` falling inside a date range."""
    inside = [
        session for session in sessions if start <= session.occurred_on <= end
    ]
    return (
        len(inside),
        sum(session.duration_minutes for session in inside),
        round(sum(session.distance_km or 0.0 for session in inside), 2),
    )


def _weekly_series(
    sessions: tuple[Activity, ...], reference: date, weeks: int, week_start: int
) -> TrendSeries:
    """The last ``weeks`` weeks, oldest first, ending with the one we are in."""
    current_start, _ = week_bounds(reference, week_start=week_start)
    points: list[TrendPoint] = []
    for back in range(max(1, weeks) - 1, -1, -1):
        start = current_start - timedelta(weeks=back)
        end = start + timedelta(days=6)
        count, minutes, distance = _bucket(sessions, start, end)
        points.append(
            TrendPoint(
                label=f"{start.day} {start.strftime('%b')}",
                start=start,
                end=end,
                sessions=count,
                minutes=minutes,
                distance_km=distance,
            )
        )
    return TrendSeries(grain="week", points=tuple(points))


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _previous_month(value: date) -> date:
    """The first of the month before ``value``'s month."""
    first = _month_start(value)
    return _month_start(first - timedelta(days=1))


def _month_end(first: date) -> date:
    """The last day of the month ``first`` opens."""
    if first.month == 12:
        return first.replace(day=31)
    return first.replace(month=first.month + 1, day=1) - timedelta(days=1)


def _monthly_series(
    sessions: tuple[Activity, ...], reference: date, months: int
) -> TrendSeries:
    """The last ``months`` months, oldest first, ending with this one."""
    starts: list[date] = [_month_start(reference)]
    for _ in range(max(1, months) - 1):
        starts.append(_previous_month(starts[-1]))
    starts.reverse()

    points: list[TrendPoint] = []
    for start in starts:
        end = _month_end(start)
        count, minutes, distance = _bucket(sessions, start, end)
        points.append(
            TrendPoint(
                label=start.strftime("%b"),
                start=start,
                end=end,
                sessions=count,
                minutes=minutes,
                distance_km=distance,
            )
        )
    return TrendSeries(grain="month", points=tuple(points))


__all__ = [
    "DEFAULT_MONTHS",
    "DEFAULT_RECENT",
    "DEFAULT_WEEKS",
    "Grain",
    "TREADMILL_TYPE",
    "TreadmillOverview",
    "TreadmillRecord",
    "TreadmillService",
    "TreadmillSummary",
    "TrendPoint",
    "TrendSeries",
]
