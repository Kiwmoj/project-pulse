"""The Personal Journey: everything that happened, in order, and the records.

Two readings of the same database.

The **journey** is a chronological list of what the student actually did:
sessions, training, achievements, quests, journal entries, milestones and
levels, each one dated from the record that produced it and labelled with
the table it came from. Filtering narrows what is shown; it never changes a
figure.

The **records** are personal bests against the student's own history, which
is the only history Pulse has. There is nothing here that ranks one student
against another, and nothing that treats a record as a target: a record is
reported as a thing that happened on a day, not as a bar to clear.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Iterable

from pulse.core.datetime_utils import (
    MONTH_NAMES,
    format_duration,
    format_short_date,
    today as today_date,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.catalog import activity_type
from pulse.services.strength_service import StrengthService

logger = get_logger(__name__)

#: The kinds of thing the journey can hold, and what to call them.
ACTIVITY: Final[str] = "activity"
TRAINING: Final[str] = "training"
STUDY: Final[str] = "study"
ACHIEVEMENT: Final[str] = "achievement"
QUEST: Final[str] = "quest"
JOURNAL: Final[str] = "journal"
LEVEL: Final[str] = "level"

KIND_LABELS: Final[dict[str, str]] = {
    ACTIVITY: "Activities",
    TRAINING: "Training",
    STUDY: "Study",
    ACHIEVEMENT: "Achievements",
    QUEST: "Quests",
    JOURNAL: "Journal",
    LEVEL: "Levels",
}
KIND_ORDER: Final[tuple[str, ...]] = (
    ACTIVITY,
    TRAINING,
    STUDY,
    ACHIEVEMENT,
    QUEST,
    JOURNAL,
    LEVEL,
)
KIND_ICONS: Final[dict[str, str]] = {
    ACTIVITY: "activity",
    TRAINING: "training",
    STUDY: "timer",
    ACHIEVEMENT: "achievements",
    QUEST: "target",
    JOURNAL: "journal",
    LEVEL: "zap",
}

#: The date filters the page offers: (label, key).
ALL_TIME: Final[str] = "all"
PERIOD_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("All", ALL_TIME),
    ("90 days", "90"),
    ("This year", "year"),
)
#: How many events one read returns.
PAGE_SIZE: Final[int] = 120
#: How many exercises the records section reports on.
MAX_EXERCISE_RECORDS: Final[int] = 5


@dataclass(frozen=True, slots=True)
class JourneyEvent:
    """One dated thing, and where it came from."""

    day: date
    kind: str
    title: str
    detail: str
    #: Sorts events that share a day; higher comes first.
    weight: int = 0
    activity_id: int | None = None

    @property
    def icon(self) -> str:
        return KIND_ICONS.get(self.kind, "dot-grid")

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind.title())

    @property
    def when_label(self) -> str:
        return format_short_date(self.day)


@dataclass(frozen=True, slots=True)
class JourneyMonth:
    """The events of one month, newest first inside it."""

    year: int
    month: int
    events: tuple[JourneyEvent, ...]

    @property
    def label(self) -> str:
        return f"{MONTH_NAMES[self.month - 1]} {self.year}"

    @property
    def summary(self) -> str:
        count = len(self.events)
        things = "entry" if count == 1 else "entries"
        return f"{count} {things}"


@dataclass(frozen=True, slots=True)
class PersonalRecord:
    """One personal best, against the student's own history."""

    key: str
    label: str
    value: str
    detail: str
    day: date | None = None
    activity_id: int | None = None

    @property
    def when_label(self) -> str:
        return format_short_date(self.day) if self.day else ""


@dataclass(frozen=True, slots=True)
class JourneyOverview:
    """Everything the Journey and Records sections print."""

    months: tuple[JourneyMonth, ...] = ()
    counts: tuple[tuple[str, int], ...] = ()
    total_events: int = 0
    records: tuple[PersonalRecord, ...] = ()
    exercise_records: tuple[PersonalRecord, ...] = ()
    shown: int = 0
    filtered_out: bool = False

    @property
    def is_empty(self) -> bool:
        return self.total_events == 0

    @property
    def has_records(self) -> bool:
        return bool(self.records or self.exercise_records)


class JourneyService:
    """Builds the chronological journey, and the personal records beside it."""

    def __init__(self, data: DataContext, strength: StrengthService | None = None) -> None:
        self._data = data
        self._strength = strength or StrengthService(data)

    # --------------------------------------------------------------- events

    def _all_activities(self) -> list:
        """Every session ever recorded, read once per call that needs them."""
        return self._data.activities.list_between(date(1970, 1, 1), date(2999, 12, 31))

    def all_events(self, activities: list | None = None) -> tuple[JourneyEvent, ...]:
        """Every dated thing in the database, newest first."""
        events: list[JourneyEvent] = []
        events.extend(self._activity_events(activities))
        events.extend(self._study_events())
        events.extend(self._achievement_events())
        events.extend(self._quest_events())
        events.extend(self._journal_events())
        events.extend(self._level_events())
        events.sort(key=lambda event: (event.day, event.weight), reverse=True)
        return tuple(events)

    def events(
        self,
        *,
        kinds: Iterable[str] | None = None,
        period: str = ALL_TIME,
        today: date | None = None,
        limit: int = PAGE_SIZE,
        events: Iterable[JourneyEvent] | None = None,
    ) -> tuple[JourneyEvent, ...]:
        wanted = set(kinds) if kinds else None
        start = _period_start(period, today or today_date())
        found = [
            event
            for event in (self.all_events() if events is None else events)
            if (wanted is None or event.kind in wanted)
            and (start is None or event.day >= start)
        ]
        return tuple(found[: max(0, limit)])

    def months(self, events: Iterable[JourneyEvent]) -> tuple[JourneyMonth, ...]:
        """Group events into months, newest month first."""
        grouped: dict[tuple[int, int], list[JourneyEvent]] = {}
        for event in events:
            grouped.setdefault((event.day.year, event.day.month), []).append(event)
        return tuple(
            JourneyMonth(year=year, month=month, events=tuple(items))
            for (year, month), items in sorted(grouped.items(), reverse=True)
        )

    def counts(
        self, events: Iterable[JourneyEvent] | None = None
    ) -> tuple[tuple[str, int], ...]:
        """How many events of each kind exist, in a stable order."""
        tally: dict[str, int] = {}
        for event in self.all_events() if events is None else events:
            tally[event.kind] = tally.get(event.kind, 0) + 1
        return tuple((kind, tally[kind]) for kind in KIND_ORDER if kind in tally)

    # -------------------------------------------------------------- sources

    def _activity_events(self, activities: list | None = None) -> list[JourneyEvent]:
        out = []
        # One read for every session's set count, rather than one query per
        # session: at a few thousand sessions the difference is the page
        # appearing at once or visibly thinking about it.
        set_counts = self._data.exercise_sets.counts_by_activity()
        for item in self._all_activities() if activities is None else activities:
            info = activity_type(item.activity_type)
            parts = [info.label, format_duration(item.duration_minutes)]
            if item.distance_km:
                parts.append(f"{item.distance_km:g} km")
            trained = item.workout_id is not None or bool(
                set_counts.get(item.id or 0)
            )
            out.append(
                JourneyEvent(
                    day=item.occurred_on,
                    kind=TRAINING if trained else ACTIVITY,
                    title=item.title,
                    detail=" - ".join(parts),
                    weight=10,
                    activity_id=item.id,
                )
            )
        return out

    def _study_events(self) -> list[JourneyEvent]:
        out = []
        for session in self._data.focus.list_recent(limit=PAGE_SIZE):
            if session.focus_seconds <= 0:
                continue
            subject = session.subject or "Focus session"
            out.append(
                JourneyEvent(
                    day=session.occurred_on,
                    kind=STUDY,
                    title=subject,
                    detail=f"{format_duration(session.focus_minutes)} of focus",
                    weight=8,
                )
            )
        return out

    def _achievement_events(self) -> list[JourneyEvent]:
        return [
            JourneyEvent(
                day=item.achieved_on,
                kind=ACHIEVEMENT,
                title=item.title,
                detail=item.description or "Achievement earned",
                weight=20,
            )
            for item in self._data.achievements.list_unlocked()
            if item.achieved_on is not None
        ]

    def _quest_events(self) -> list[JourneyEvent]:
        out = []
        for quest in self._data.quests.list_with_status("completed"):
            # A completed quest is in the database whether or not the moment
            # it was completed was written down, so it falls back through the
            # dates it does have rather than being dropped from the journey.
            day = _stamp_day(quest.completed_at)
            if day is None:
                day = quest.ends_on or quest.starts_on or _stamp_day(quest.created_at)
            if day is None:
                logger.debug("Completed quest %s has no date at all", quest.id)
                continue
            out.append(
                JourneyEvent(
                    day=day,
                    kind=QUEST,
                    title=quest.title,
                    detail=quest.detail or "Quest completed",
                    weight=18,
                )
            )
        return out

    def _journal_events(self) -> list[JourneyEvent]:
        return [
            JourneyEvent(
                day=entry.entry_date,
                kind=JOURNAL,
                title=entry.heading,
                detail="Marked as a milestone" if entry.is_milestone else "Journal entry",
                weight=15 if entry.is_milestone else 5,
            )
            for entry in self._data.journal.list_all()
        ]

    def _level_events(self) -> list[JourneyEvent]:
        return [
            JourneyEvent(
                day=milestone.reached_on,
                kind=LEVEL,
                title=f"Reached level {milestone.level}",
                detail=f"{milestone.total_xp} XP by then",
                weight=25,
            )
            for milestone in self._data.levels.list_all()
        ]

    # -------------------------------------------------------------- records

    def records(self, activities: list | None = None) -> tuple[PersonalRecord, ...]:
        """Personal bests, each one a day that happened."""
        activities = self._all_activities() if activities is None else activities
        out: list[PersonalRecord] = []

        timed = [item for item in activities if item.duration_minutes > 0]
        if timed:
            longest = max(timed, key=lambda item: item.duration_minutes)
            out.append(
                PersonalRecord(
                    key="longest_session",
                    label="Longest session",
                    value=format_duration(longest.duration_minutes),
                    detail=longest.title,
                    day=longest.occurred_on,
                    activity_id=longest.id,
                )
            )

        measured = [item for item in activities if item.distance_km]
        if measured:
            furthest = max(measured, key=lambda item: item.distance_km or 0)
            out.append(
                PersonalRecord(
                    key="furthest",
                    label="Furthest",
                    value=f"{furthest.distance_km:g} km",
                    detail=furthest.title,
                    day=furthest.occurred_on,
                    activity_id=furthest.id,
                )
            )

        weekly = self._busiest_week(activities)
        if weekly is not None:
            start, minutes, days = weekly
            out.append(
                PersonalRecord(
                    key="busiest_week",
                    label="Busiest week",
                    value=format_duration(minutes),
                    detail=(
                        f"week beginning {format_short_date(start)}, "
                        f"{days} days with something recorded"
                    ),
                )
            )

        focus = [
            session
            for session in self._data.focus.list_recent(limit=500)
            if session.focus_seconds > 0
        ]
        if focus:
            longest_focus = max(focus, key=lambda session: session.focus_seconds)
            out.append(
                PersonalRecord(
                    key="longest_focus",
                    label="Longest focus session",
                    value=format_duration(longest_focus.focus_minutes),
                    detail=longest_focus.subject or "No subject recorded",
                    day=longest_focus.occurred_on,
                )
            )

        total = sum(item.duration_minutes for item in activities)
        if total:
            out.append(
                PersonalRecord(
                    key="lifetime",
                    label="Recorded in total",
                    value=format_duration(total),
                    detail=f"across {len(activities)} sessions",
                )
            )
        return tuple(out)

    def exercise_records(
        self, *, limit: int = MAX_EXERCISE_RECORDS
    ) -> tuple[PersonalRecord, ...]:
        """The heaviest logged set for each movement, as it was logged."""
        counts = self._data.exercise_sets.counts_by_exercise()
        ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        out: list[PersonalRecord] = []
        for exercise_id, _count in ranked:
            progression = self._strength.progression(exercise_id)
            if progression is None or progression.is_empty:
                continue
            best_day = None
            best_weight = None
            for point in progression.points:
                if point.heaviest_kg is not None and (
                    best_weight is None or point.heaviest_kg > best_weight
                ):
                    best_weight = point.heaviest_kg
                    best_day = point.day
            if best_weight is None:
                sets = sum(point.sets for point in progression.points)
                out.append(
                    PersonalRecord(
                        key=f"exercise_{exercise_id}",
                        label=progression.exercise.name,
                        value=f"{sets} sets",
                        detail="no weights logged",
                        day=progression.points[-1].day,
                    )
                )
            else:
                out.append(
                    PersonalRecord(
                        key=f"exercise_{exercise_id}",
                        label=progression.exercise.name,
                        value=f"{best_weight:g} kg",
                        detail="heaviest set logged",
                        day=best_day,
                    )
                )
            if len(out) >= max(0, limit):
                break
        return tuple(out)

    def _busiest_week(self, activities) -> tuple[date, int, int] | None:
        weeks: dict[date, tuple[int, set[date]]] = {}
        for item in activities:
            start, _end = week_bounds(item.occurred_on, week_start=0)
            minutes, days = weeks.get(start, (0, set()))
            weeks[start] = (minutes + item.duration_minutes, days | {item.occurred_on})
        if not weeks:
            return None
        start, (minutes, days) = max(
            weeks.items(), key=lambda pair: (pair[1][0], len(pair[1][1]))
        )
        return (start, minutes, len(days)) if minutes else None

    # -------------------------------------------------------------- overview

    def overview(
        self,
        *,
        kinds: Iterable[str] | None = None,
        period: str = ALL_TIME,
        today: date | None = None,
    ) -> JourneyOverview:
        # Read the journey once and use it for both the filtered list and
        # the counts on the chips, rather than assembling it twice.
        activities = self._all_activities()
        everything = self.all_events(activities)
        shown = self.events(
            kinds=kinds, period=period, today=today, events=everything
        )
        counts = self.counts(everything)
        total = sum(count for _kind, count in counts)
        return JourneyOverview(
            months=self.months(shown),
            counts=counts,
            total_events=total,
            records=self.records(activities),
            exercise_records=self.exercise_records(),
            shown=len(shown),
            filtered_out=bool(total and not shown),
        )


def _stamp_day(stamp: str | None) -> date | None:
    """The date part of a stored timestamp, or ``None`` if it has none."""
    if not stamp:
        return None
    try:
        return date.fromisoformat(stamp[:10])
    except ValueError:
        logger.debug("Unreadable timestamp in the journey: %r", stamp)
        return None


def _period_start(period: str, today: date) -> date | None:
    if period == "year":
        return date(today.year, 1, 1)
    if period.isdigit():
        return today - timedelta(days=int(period) - 1)
    return None
