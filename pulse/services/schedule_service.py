"""The weekly schedule: layout, free time and timetable edits.

The calendar's hard problem is overlapping commitments. Working out how many
columns a clash needs is a scheduling question, not a drawing question, so it
is solved here and the calendar widget simply renders the columns it is given.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Final, Iterable, Sequence

from pulse.core.datetime_utils import format_time, today, week_bounds
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import SchoolScheduleEntry

logger = get_logger(__name__)

#: The hours a school day is drawn across when nothing forces a wider window.
DEFAULT_DAY_START_MINUTE: Final[int] = 8 * 60
DEFAULT_DAY_END_MINUTE: Final[int] = 17 * 60

#: A gap shorter than this is not worth suggesting anything for.
MIN_USEFUL_GAP_MINUTES: Final[int] = 20


@dataclass(frozen=True, slots=True)
class PositionedEntry:
    """One commitment, with the column it occupies when entries clash."""

    entry: SchoolScheduleEntry
    column: int
    column_count: int

    @property
    def is_clashing(self) -> bool:
        return self.column_count > 1


@dataclass(frozen=True, slots=True)
class DaySchedule:
    """One weekday's commitments, laid out."""

    day_of_week: int
    day: date | None
    entries: tuple[PositionedEntry, ...]

    @property
    def is_empty(self) -> bool:
        return not self.entries

    @property
    def count(self) -> int:
        return len(self.entries)

    @property
    def total_minutes(self) -> int:
        return sum(item.entry.duration_minutes for item in self.entries)

    @property
    def first_minute(self) -> int | None:
        return min((item.entry.start_minute for item in self.entries), default=None)

    @property
    def last_minute(self) -> int | None:
        return max((item.entry.end_minute for item in self.entries), default=None)

    @property
    def has_clash(self) -> bool:
        return any(item.is_clashing for item in self.entries)

    def ordered(self) -> tuple[SchoolScheduleEntry, ...]:
        return tuple(item.entry for item in self.entries)


@dataclass(frozen=True, slots=True)
class WeekSchedule:
    """Seven laid-out days plus the vertical window they need."""

    start: date
    end: date
    days: tuple[DaySchedule, ...]

    @property
    def is_empty(self) -> bool:
        return all(day.is_empty for day in self.days)

    @property
    def entry_count(self) -> int:
        return sum(day.count for day in self.days)

    @property
    def window(self) -> tuple[int, int]:
        """The minute range the grid must cover, in whole hours."""
        starts = [day.first_minute for day in self.days if day.first_minute is not None]
        ends = [day.last_minute for day in self.days if day.last_minute is not None]
        first = min(starts) if starts else DEFAULT_DAY_START_MINUTE
        last = max(ends) if ends else DEFAULT_DAY_END_MINUTE
        first = min(first, DEFAULT_DAY_START_MINUTE)
        last = max(last, DEFAULT_DAY_END_MINUTE)
        return (first // 60) * 60, -(-last // 60) * 60

    def day_for(self, day_of_week: int) -> DaySchedule:
        return self.days[day_of_week % 7]


@dataclass(frozen=True, slots=True)
class FreeGap:
    """Unbooked time between two commitments (or around the day's edges)."""

    day_of_week: int
    start: time
    end: time
    minutes: int
    after: str | None
    before: str | None

    @property
    def range_label(self) -> str:
        return f"{format_time(self.start)} - {format_time(self.end)}"

    def describe(self) -> str:
        """A sentence naming what the gap sits between."""
        if self.after and self.before:
            return f"between {self.after} and {self.before}"
        if self.after:
            return f"after {self.after}"
        if self.before:
            return f"before {self.before}"
        return "with nothing else booked"


class ScheduleService:
    """Reads and writes the weekly timetable."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------------ reads

    def week(self, reference: date | None = None) -> WeekSchedule:
        """The whole week containing ``reference``, laid out for the calendar."""
        day = reference or today()
        start, end = week_bounds(day, week_start=0)
        grouped = self._data.schedule.by_day()
        days = tuple(
            DaySchedule(
                day_of_week=index,
                day=start + timedelta(days=index),
                entries=layout_day(grouped.get(index, ())),
            )
            for index in range(7)
        )
        return WeekSchedule(start=start, end=end, days=days)

    def day(self, reference: date | None = None) -> DaySchedule:
        """One day, laid out. Used by the daily timeline."""
        when = reference or today()
        entries = self._data.schedule.list_for_day(when.weekday())
        return DaySchedule(
            day_of_week=when.weekday(),
            day=when,
            entries=layout_day(entries),
        )

    def entries_for_day(self, day_of_week: int) -> list[SchoolScheduleEntry]:
        return self._data.schedule.list_for_day(day_of_week)

    def free_gaps(
        self,
        day_of_week: int,
        *,
        after: time | None = None,
        minimum_minutes: int = MIN_USEFUL_GAP_MINUTES,
        window: tuple[int, int] | None = None,
    ) -> list[FreeGap]:
        """Unbooked stretches on a day, longest first.

        Only gaps inside the day's own span are reported: a timetable that
        ends at 15:30 does not turn the rest of the evening into a "gap", and
        a day with nothing on it produces no gaps at all rather than a
        meaningless twenty-four hour one.
        """
        entries = sorted(
            self._data.schedule.list_for_day(day_of_week),
            key=lambda item: (item.start_minute, item.end_minute),
        )
        if not entries:
            return []

        floor = after.hour * 60 + after.minute if after is not None else 0
        low, high = window or (entries[0].start_minute, entries[-1].end_minute)

        gaps: list[FreeGap] = []
        cursor = low
        previous: SchoolScheduleEntry | None = None
        for entry in entries:
            if entry.start_minute > cursor:
                gaps.append(
                    _gap(day_of_week, cursor, entry.start_minute, previous, entry, floor)
                )
            cursor = max(cursor, entry.end_minute)
            previous = entry
        if high > cursor:
            gaps.append(_gap(day_of_week, cursor, high, previous, None, floor))

        usable = [gap for gap in gaps if gap is not None and gap.minutes >= minimum_minutes]
        usable.sort(key=lambda gap: gap.minutes, reverse=True)
        return usable

    # ----------------------------------------------------------------- writes

    def add(self, entry: SchoolScheduleEntry) -> SchoolScheduleEntry:
        saved = self._data.schedule.add(entry)
        logger.info("Schedule entry added: %s (day %s)", saved.title, saved.day_of_week)
        return saved

    def update(self, entry: SchoolScheduleEntry) -> SchoolScheduleEntry:
        saved = self._data.schedule.update(entry)
        logger.info("Schedule entry updated: id=%s", saved.id)
        return saved

    def delete(self, entry_id: int) -> bool:
        removed = self._data.schedule.delete(entry_id)
        if removed:
            logger.info("Schedule entry deleted: id=%s", entry_id)
        return removed

    def clashes_with(self, entry: SchoolScheduleEntry) -> list[SchoolScheduleEntry]:
        """Existing entries this one would overlap, excluding itself."""
        return [
            other
            for other in self._data.schedule.list_for_day(entry.day_of_week)
            if other.id != entry.id and entry.overlaps(other)
        ]


# --------------------------------------------------------------------- layout


def layout_day(entries: Iterable[SchoolScheduleEntry]) -> tuple[PositionedEntry, ...]:
    """Assign overlapping entries to side-by-side columns.

    Entries are walked in start order and placed in the first column that is
    already free. A run of entries that overlap each other forms a cluster,
    and every entry in a cluster is given the same column count so the drawn
    blocks line up instead of each choosing its own width.
    """
    ordered = sorted(entries, key=lambda item: (item.start_minute, item.end_minute))
    if not ordered:
        return ()

    positioned: list[PositionedEntry] = []
    cluster: list[tuple[SchoolScheduleEntry, int]] = []
    column_ends: list[int] = []
    cluster_end = -1

    def flush() -> None:
        width = len(column_ends)
        for entry, column in cluster:
            positioned.append(
                PositionedEntry(entry=entry, column=column, column_count=width)
            )

    for entry in ordered:
        if cluster and entry.start_minute >= cluster_end:
            flush()
            cluster = []
            column_ends = []
            cluster_end = -1

        column = next(
            (index for index, end in enumerate(column_ends) if end <= entry.start_minute),
            len(column_ends),
        )
        if column == len(column_ends):
            column_ends.append(entry.end_minute)
        else:
            column_ends[column] = entry.end_minute

        cluster.append((entry, column))
        cluster_end = max(cluster_end, entry.end_minute)

    flush()
    positioned.sort(key=lambda item: (item.entry.start_minute, item.column))
    return tuple(positioned)


def _gap(
    day_of_week: int,
    start_minute: int,
    end_minute: int,
    after: SchoolScheduleEntry | None,
    before: SchoolScheduleEntry | None,
    floor: int,
) -> FreeGap | None:
    """Build a gap, trimmed to start no earlier than ``floor``."""
    start_minute = max(start_minute, floor)
    if end_minute <= start_minute:
        return None
    return FreeGap(
        day_of_week=day_of_week,
        start=time(hour=start_minute // 60, minute=start_minute % 60),
        end=time(hour=min(23, end_minute // 60), minute=end_minute % 60),
        minutes=end_minute - start_minute,
        after=after.title if after else None,
        before=before.title if before else None,
    )


def total_minutes(entries: Sequence[SchoolScheduleEntry]) -> int:
    return sum(entry.duration_minutes for entry in entries)
