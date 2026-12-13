"""The strength lab: the exercise catalogue, logged sets and progression.

A plan says what to do; this says what was done. The two are kept apart on
purpose. A plan's "3 x 8-12 at 16 kg" is an intention, and reading it back as
if it were a record would turn a wish into a measurement.

Nothing here estimates. There is no one-rep-max formula, no projected total
and no suggestion to add weight: those are models of a body, not records of
one. Progression is the sets that were logged, in the order they happened.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Final, Sequence

from pulse.core.datetime_utils import format_short_date
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity, Exercise, ExerciseSet
from pulse.services.catalog import muscle_group

logger = get_logger(__name__)

#: ``(label, key)`` pairs for the catalogue's order selector.
CATALOGUE_SORT_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Name", "name"),
    ("Group", "group"),
    ("Last logged", "recent"),
    ("Most logged", "most"),
)
_SORT_KEYS: Final[frozenset[str]] = frozenset(key for _label, key in CATALOGUE_SORT_CHOICES)
#: Orders that cannot be expressed in SQL because they read the set log.
_SORTS_APPLIED_HERE: Final[frozenset[str]] = frozenset({"recent", "most"})

#: How many logged sessions the section carries by default.
DEFAULT_SESSIONS: Final[int] = 8


@dataclass(frozen=True, slots=True)
class CatalogueFilter:
    """What the student has narrowed the catalogue to."""

    groups: frozenset[str] = frozenset()
    search: str = ""
    sort: str = "name"

    @property
    def is_narrowed(self) -> bool:
        return bool(self.groups or self.search.strip())

    def with_group_toggled(self, key: str) -> "CatalogueFilter":
        groups = set(self.groups)
        groups.symmetric_difference_update({key})
        return replace(self, groups=frozenset(groups))

    def with_search(self, text: str) -> "CatalogueFilter":
        return replace(self, search=text)

    def with_sort(self, sort: str) -> "CatalogueFilter":
        return replace(self, sort=sort if sort in _SORT_KEYS else "name")

    def cleared(self) -> "CatalogueFilter":
        return CatalogueFilter(sort=self.sort)


@dataclass(frozen=True, slots=True)
class ExerciseUsage:
    """What a movement has actually had done to it."""

    sessions: int
    sets: int
    last_used: date | None
    heaviest_kg: float | None
    best_volume_kg: float | None

    @property
    def has_been_used(self) -> bool:
        return self.sessions > 0


NO_USAGE: Final[ExerciseUsage] = ExerciseUsage(
    sessions=0, sets=0, last_used=None, heaviest_kg=None, best_volume_kg=None
)


@dataclass(frozen=True, slots=True)
class CatalogueEntry:
    """One movement, with its use."""

    exercise: Exercise
    usage: ExerciseUsage

    @property
    def id(self) -> int | None:
        return self.exercise.id

    @property
    def name(self) -> str:
        return self.exercise.name

    @property
    def group(self) -> str:
        return self.exercise.muscle_group

    @property
    def group_label(self) -> str:
        return muscle_group(self.exercise.muscle_group).label

    @property
    def equipment(self) -> str | None:
        return self.exercise.equipment


@dataclass(frozen=True, slots=True)
class StrengthSummary:
    """Everything logged, added up."""

    exercises: int
    sessions: int
    sets: int
    volume_kg: float
    last_session: date | None

    @property
    def has_records(self) -> bool:
        return self.sessions > 0


@dataclass(frozen=True, slots=True)
class Catalogue:
    """The catalogue as the page draws it."""

    filter: CatalogueFilter
    entries: tuple[CatalogueEntry, ...]
    summary: StrengthSummary
    total_stored: int

    @property
    def has_entries(self) -> bool:
        return bool(self.entries)

    @property
    def is_empty(self) -> bool:
        """Nothing stored at all, as opposed to nothing matching."""
        return self.total_stored == 0


@dataclass(frozen=True, slots=True)
class ProgressionPoint:
    """One day's work on one movement."""

    day: date
    sets: int
    reps: int | None
    heaviest_kg: float | None
    volume_kg: float | None

    @property
    def tooltip(self) -> str:
        """What this day held, in words, for the chart above it."""
        parts = [f"{self.sets} {'set' if self.sets == 1 else 'sets'}"]
        if self.reps is not None:
            parts.append(f"{self.reps} reps")
        if self.heaviest_kg is not None:
            parts.append(f"heaviest {self.heaviest_kg:g} kg")
        return f"{format_short_date(self.day)}: " + ", ".join(parts)


@dataclass(frozen=True, slots=True)
class Progression:
    """How one movement has gone, day by day, oldest first."""

    exercise: Exercise
    points: tuple[ProgressionPoint, ...]

    @property
    def is_empty(self) -> bool:
        return not self.points

    @property
    def has_weights(self) -> bool:
        """True when at least one set carried a weight worth plotting."""
        return any(point.heaviest_kg is not None for point in self.points)

    @property
    def peak_weight_kg(self) -> float | None:
        weights = [p.heaviest_kg for p in self.points if p.heaviest_kg is not None]
        return max(weights) if weights else None

    @property
    def total_sets(self) -> int:
        return sum(point.sets for point in self.points)


@dataclass(frozen=True, slots=True)
class LoggedSession:
    """A recorded session together with the sets logged inside it."""

    activity: Activity
    sets: tuple[ExerciseSet, ...]

    @property
    def set_count(self) -> int:
        return len(self.sets)

    @property
    def exercise_names(self) -> tuple[str, ...]:
        """The movements in it, in the order they were done, without repeats."""
        seen: list[str] = []
        for logged in self.sets:
            if logged.exercise_name not in seen:
                seen.append(logged.exercise_name)
        return tuple(seen)

    @property
    def volume_kg(self) -> float | None:
        """Weight moved, or ``None`` when no set carried both a weight and reps."""
        volumes = [logged.volume_kg for logged in self.sets if logged.volume_kg is not None]
        return round(sum(volumes), 1) if volumes else None


class StrengthService:
    """The catalogue, the set log, and what can be read back from them."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------- catalogue

    def catalogue(self, catalogue_filter: CatalogueFilter | None = None) -> Catalogue:
        """The catalogue, narrowed and ordered as the filter asks."""
        active = catalogue_filter or CatalogueFilter()
        sort = active.sort if active.sort in _SORT_KEYS else "name"
        sql_sort = "name" if sort in _SORTS_APPLIED_HERE else sort

        stored = self._data.exercises.list_filtered(
            groups=sorted(active.groups) or None, sort=sql_sort
        )
        usage = self._usage_by_exercise()
        entries = [
            CatalogueEntry(
                exercise=exercise,
                usage=usage.get(exercise.id or -1, NO_USAGE),
            )
            for exercise in stored
        ]

        needle = active.search.strip().lower()
        if needle:
            entries = [entry for entry in entries if _matches(entry, needle)]

        if sort == "recent":
            entries.sort(
                key=lambda entry: (
                    entry.usage.last_used is None,
                    -entry.usage.last_used.toordinal() if entry.usage.last_used else 0,
                    entry.name.lower(),
                )
            )
        elif sort == "most":
            entries.sort(key=lambda entry: (-entry.usage.sets, entry.name.lower()))

        return Catalogue(
            filter=active,
            entries=tuple(entries),
            summary=self.summary(),
            total_stored=self._data.exercises.count(),
        )

    def entry(self, exercise_id: int) -> CatalogueEntry | None:
        exercise = self._data.exercises.get(exercise_id)
        if exercise is None:
            return None
        usage = self._usage_by_exercise().get(exercise_id, NO_USAGE)
        return CatalogueEntry(exercise=exercise, usage=usage)

    def group_counts(self) -> dict[str, int]:
        """How many entries each group holds. A group with none is absent."""
        return self._data.exercises.group_counts()

    def save_exercise(self, exercise: Exercise) -> Exercise:
        """Add or rewrite a catalogue entry."""
        if exercise.id is None:
            return self._data.exercises.add(exercise)
        return self._data.exercises.update(exercise)

    def delete_exercise(self, exercise_id: int) -> bool:
        """Remove an entry. Sets already logged against it are kept.

        The link is cleared rather than the history: the student did the work,
        and tidying the catalogue should not rewrite what happened.
        """
        return self._data.exercises.delete(exercise_id)

    # ------------------------------------------------------------- summaries

    def summary(self) -> StrengthSummary:
        sessions = self._logged_sessions()
        volumes = [
            logged.volume_kg for logged in sessions if logged.volume_kg is not None
        ]
        return StrengthSummary(
            exercises=self._data.exercises.count(),
            sessions=len(sessions),
            sets=sum(logged.set_count for logged in sessions),
            volume_kg=round(sum(volumes), 1),
            last_session=max(
                (logged.activity.occurred_on for logged in sessions), default=None
            ),
        )

    def sessions(self, limit: int | None = DEFAULT_SESSIONS) -> tuple[LoggedSession, ...]:
        """Logged sessions, newest first."""
        found = self._logged_sessions()
        found.sort(key=lambda logged: (logged.activity.occurred_on, logged.activity.id or 0), reverse=True)
        return tuple(found[:limit] if limit else found)

    def session_for(self, activity_id: int) -> LoggedSession | None:
        activity = self._data.activities.get(activity_id)
        if activity is None:
            return None
        return LoggedSession(
            activity=activity,
            sets=tuple(self._data.exercise_sets.list_for_activity(activity_id)),
        )

    def progression(self, exercise_id: int) -> Progression | None:
        """One movement's logged sets, gathered a day at a time."""
        exercise = self._data.exercises.get(exercise_id)
        if exercise is None:
            return None

        by_day: dict[date, list[ExerciseSet]] = {}
        for day, logged in self._data.exercise_sets.list_for_exercise(exercise_id):
            by_day.setdefault(day, []).append(logged)

        points: list[ProgressionPoint] = []
        for day in sorted(by_day):
            logged_sets = by_day[day]
            reps = [s.reps for s in logged_sets if s.reps is not None]
            weights = [s.weight_kg for s in logged_sets if s.weight_kg is not None]
            volumes = [s.volume_kg for s in logged_sets if s.volume_kg is not None]
            points.append(
                ProgressionPoint(
                    day=day,
                    sets=len(logged_sets),
                    reps=sum(reps) if reps else None,
                    heaviest_kg=max(weights) if weights else None,
                    volume_kg=round(sum(volumes), 1) if volumes else None,
                )
            )
        return Progression(exercise=exercise, points=tuple(points))

    # ---------------------------------------------------------------- writes

    def log_session(
        self, activity: Activity, sets: Sequence[ExerciseSet]
    ) -> LoggedSession:
        """Record a session and the sets in it, together or not at all.

        A movement that is not in the catalogue yet is added as the session is
        logged: the catalogue is a record of what has been done, not a list
        that has to be curated before anything can be written down.
        """
        with self._data.db.transaction():
            saved = (
                self._data.activities.add(activity)
                if activity.id is None
                else self._data.activities.update(activity)
            )
            prepared = [
                logged.model_copy(
                    update={
                        "activity_id": saved.id,
                        "exercise_id": self._entry_id_for(logged),
                    }
                )
                for logged in sets
            ]
            stored = self._data.exercise_sets.replace_for_activity(saved.id, prepared)

        logger.info(
            "Strength session logged: %s (%d set(s))", saved.title, len(stored)
        )
        return LoggedSession(activity=saved, sets=tuple(stored))

    def _entry_id_for(self, logged: ExerciseSet) -> int | None:
        """The catalogue id this set belongs to, creating the entry if needed."""
        if logged.exercise_id is not None:
            return logged.exercise_id
        entry = self._data.exercises.ensure(logged.exercise_name)
        return entry.id

    # --------------------------------------------------------------- reading

    def _logged_sessions(self) -> list[LoggedSession]:
        """Every session that has at least one set logged against it."""
        grouped = self._data.exercise_sets.by_activity()
        sessions: list[LoggedSession] = []
        for activity_id, logged_sets in grouped.items():
            activity = self._data.activities.get(activity_id)
            if activity is None:  # pragma: no cover - cascade removes these
                continue
            sessions.append(LoggedSession(activity=activity, sets=tuple(logged_sets)))
        return sessions

    def _usage_by_exercise(self) -> dict[int, ExerciseUsage]:
        """Use for every catalogue entry, read in one pass over the set log."""
        sets_by_exercise = self._data.exercise_sets.counts_by_exercise()
        sessions_by_exercise = self._data.exercise_sets.session_counts_by_exercise()
        last_used = self._data.exercises.last_used()

        heaviest: dict[int, float] = {}
        best_volume: dict[int, float] = {}
        day_volume: dict[tuple[int, date], float] = {}
        for exercise_id in sets_by_exercise:
            for day, logged in self._data.exercise_sets.list_for_exercise(exercise_id):
                if logged.weight_kg is not None:
                    heaviest[exercise_id] = max(
                        heaviest.get(exercise_id, 0.0), logged.weight_kg
                    )
                if logged.volume_kg is not None:
                    key = (exercise_id, day)
                    day_volume[key] = day_volume.get(key, 0.0) + logged.volume_kg
        for (exercise_id, _day), volume in day_volume.items():
            best_volume[exercise_id] = max(best_volume.get(exercise_id, 0.0), volume)

        return {
            exercise_id: ExerciseUsage(
                sessions=sessions_by_exercise.get(exercise_id, 0),
                sets=count,
                last_used=last_used.get(exercise_id),
                heaviest_kg=heaviest.get(exercise_id),
                best_volume_kg=round(best_volume[exercise_id], 1)
                if exercise_id in best_volume
                else None,
            )
            for exercise_id, count in sets_by_exercise.items()
        }


def _matches(entry: CatalogueEntry, needle: str) -> bool:
    haystack = [entry.name.lower(), entry.group_label.lower()]
    if entry.equipment:
        haystack.append(entry.equipment.lower())
    if entry.exercise.notes:
        haystack.append(entry.exercise.notes.lower())
    return any(needle in field for field in haystack)


__all__ = [
    "CATALOGUE_SORT_CHOICES",
    "Catalogue",
    "CatalogueEntry",
    "CatalogueFilter",
    "ExerciseUsage",
    "LoggedSession",
    "Progression",
    "ProgressionPoint",
    "StrengthService",
    "StrengthSummary",
]
