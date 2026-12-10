"""The activity feed: filtering, grouping and summarising recorded activity.

The service owns every rule about *which* activities are shown and how they
are grouped; the page above it only renders what it is handed. Nothing here
estimates or fills in a value - a summary of an empty feed is a summary of
zero, and a distance that was never recorded stays ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import (
    format_relative_date,
    today,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity
from pulse.services.catalog import activity_type

logger = get_logger(__name__)

#: ``(label, key)`` pairs for the period selector.
PERIOD_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("All time", "all"),
    ("This week", "week"),
    ("Last 30 days", "month"),
    ("This year", "year"),
)

SORT_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Newest", "newest"),
    ("Oldest", "oldest"),
    ("Longest", "longest"),
    ("Shortest", "shortest"),
)

_PERIOD_KEYS: Final[frozenset[str]] = frozenset(key for _label, key in PERIOD_CHOICES)
_SORT_KEYS: Final[frozenset[str]] = frozenset(key for _label, key in SORT_CHOICES)


@dataclass(frozen=True, slots=True)
class FeedFilter:
    """What the user has asked the feed to show."""

    types: frozenset[str] = frozenset()
    period: str = "all"
    sort: str = "newest"
    search: str = ""

    @property
    def is_narrowed(self) -> bool:
        """True when anything other than the default view is being shown."""
        return bool(self.types) or self.period != "all" or bool(self.search.strip())

    def with_type_toggled(self, key: str) -> "FeedFilter":
        types = set(self.types)
        types.symmetric_difference_update({key})
        return replace(self, types=frozenset(types))

    def with_period(self, period: str) -> "FeedFilter":
        return replace(self, period=period if period in _PERIOD_KEYS else "all")

    def with_sort(self, sort: str) -> "FeedFilter":
        return replace(self, sort=sort if sort in _SORT_KEYS else "newest")

    def with_search(self, text: str) -> "FeedFilter":
        return replace(self, search=text)

    def cleared(self) -> "FeedFilter":
        return FeedFilter(sort=self.sort)

    def date_range(self, reference: date | None = None) -> tuple[date | None, date | None]:
        """The inclusive date window this filter's period describes."""
        day = reference or today()
        if self.period == "week":
            return week_bounds(day)
        if self.period == "month":
            return day - timedelta(days=29), day
        if self.period == "year":
            return date(day.year, 1, 1), date(day.year, 12, 31)
        return None, None


@dataclass(frozen=True, slots=True)
class FeedGroup:
    """Activities that happened on one day."""

    day: date
    label: str
    activities: tuple[Activity, ...]

    @property
    def total_minutes(self) -> int:
        return sum(item.duration_minutes for item in self.activities)

    @property
    def total_distance_km(self) -> float:
        return sum(item.distance_km or 0.0 for item in self.activities)


@dataclass(frozen=True, slots=True)
class FeedSummary:
    """Totals for the activities currently shown."""

    count: int
    total_minutes: int
    total_distance_km: float
    active_days: int
    longest_minutes: int

    @property
    def is_empty(self) -> bool:
        return self.count == 0

    @property
    def average_minutes(self) -> int:
        return round(self.total_minutes / self.count) if self.count else 0


@dataclass(frozen=True, slots=True)
class ActivityFeed:
    """One rendered view of the activity history."""

    filter: FeedFilter
    groups: tuple[FeedGroup, ...]
    summary: FeedSummary
    #: Activities stored in total, ignoring the filter. Lets the page tell
    #: "nothing recorded yet" apart from "nothing matches this filter".
    total_stored: int

    @property
    def is_empty(self) -> bool:
        return not self.groups

    @property
    def has_records(self) -> bool:
        return self.total_stored > 0


class ActivityService:
    """Reads, writes and summarises recorded activities."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------------ reads

    def feed(
        self,
        feed_filter: FeedFilter | None = None,
        *,
        reference: date | None = None,
    ) -> ActivityFeed:
        """Build the feed for ``feed_filter`` (default: everything, newest first)."""
        active = feed_filter or FeedFilter()
        start, end = active.date_range(reference)

        activities = self._data.activities.list_filtered(
            types=sorted(active.types) if active.types else None,
            start=start,
            end=end,
            sort=active.sort,
        )

        needle = active.search.strip().lower()
        if needle:
            activities = [item for item in activities if _matches(item, needle)]

        feed = ActivityFeed(
            filter=active,
            groups=_group_by_day(activities, active.sort),
            summary=_summarise(activities),
            total_stored=self._data.activities.count(),
        )
        logger.debug(
            "Activity feed: %s of %s records (period=%s types=%s)",
            feed.summary.count,
            feed.total_stored,
            active.period,
            sorted(active.types) or "all",
        )
        return feed

    def recent(self, limit: int = 5) -> tuple[Activity, ...]:
        return tuple(self._data.activities.list_recent(limit))

    def get(self, activity_id: int) -> Activity | None:
        return self._data.activities.get(activity_id)

    def type_counts(self) -> dict[str, int]:
        """How many activities exist per type, for the filter chips."""
        counts: dict[str, int] = {}
        for item in self._data.activities.list_filtered():
            counts[item.activity_type] = counts.get(item.activity_type, 0) + 1
        return counts

    # ----------------------------------------------------------------- writes

    def add(self, activity: Activity) -> Activity:
        saved = self._data.activities.add(activity)
        logger.info(
            "Activity recorded: %s (%s, %s min)",
            saved.title,
            saved.activity_type,
            saved.duration_minutes,
        )
        return saved

    def update(self, activity: Activity) -> Activity:
        saved = self._data.activities.update(activity)
        logger.info("Activity updated: id=%s %s", saved.id, saved.title)
        return saved

    def delete(self, activity_id: int) -> bool:
        removed = self._data.activities.delete(activity_id)
        if removed:
            logger.info("Activity deleted: id=%s", activity_id)
        return removed


# --------------------------------------------------------------------- helpers


def _matches(activity: Activity, needle: str) -> bool:
    """Case-insensitive search across the fields a person would search by."""
    haystacks = (
        activity.title,
        activity.notes or "",
        activity_type(activity.activity_type).label,
    )
    return any(needle in field.lower() for field in haystacks)


def _group_by_day(activities: list[Activity], sort: str) -> tuple[FeedGroup, ...]:
    """Group into day buckets, keeping the order the sort produced."""
    order: list[date] = []
    buckets: dict[date, list[Activity]] = {}
    for item in activities:
        if item.occurred_on not in buckets:
            buckets[item.occurred_on] = []
            order.append(item.occurred_on)
        buckets[item.occurred_on].append(item)

    # Duration sorts jump between days, so a day heading would be misleading;
    # those views are presented as one continuous list.
    if sort in {"longest", "shortest"}:
        if not activities:
            return ()
        return (FeedGroup(day=activities[0].occurred_on, label="", activities=tuple(activities)),)

    return tuple(
        FeedGroup(day=day, label=format_relative_date(day), activities=tuple(buckets[day]))
        for day in order
    )


def _summarise(activities: list[Activity]) -> FeedSummary:
    return FeedSummary(
        count=len(activities),
        total_minutes=sum(item.duration_minutes for item in activities),
        total_distance_km=sum(item.distance_km or 0.0 for item in activities),
        active_days=len({item.occurred_on for item in activities}),
        longest_minutes=max((item.duration_minutes for item in activities), default=0),
    )
