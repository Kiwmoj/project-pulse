"""The plan library: reusable training plans, and the use they have had.

The service owns every rule about which plans are shown, how they are ordered
and what "used" means; the page above it only renders what it is handed.

Nothing here estimates. A plan's use is counted from the activities that were
actually recorded from it - no adherence percentage, no streak, no target
hit-rate, because none of those are backed by a record. A plan that has never
been used says so, rather than showing a zero that looks like a measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Final, Sequence

from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity, Workout, WorkoutExercise
from pulse.services.catalog import workout_focus

logger = get_logger(__name__)

#: ``(label, key)`` pairs for the library's order selector.
PLAN_SORT_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Name", "name"),
    ("Newest", "newest"),
    ("Last used", "recent"),
    ("Longest", "longest"),
    ("Shortest", "shortest"),
)

_SORT_KEYS: Final[frozenset[str]] = frozenset(key for _label, key in PLAN_SORT_CHOICES)

#: Orders the repository cannot do, because they depend on recorded activity.
_SORTS_APPLIED_HERE: Final[frozenset[str]] = frozenset({"recent"})

#: How many past sessions a plan card lists.
RECENT_SESSION_LIMIT: Final[int] = 3


@dataclass(frozen=True, slots=True)
class PlanFilter:
    """What the user has asked the plan library to show."""

    focuses: frozenset[str] = frozenset()
    search: str = ""
    sort: str = "name"

    @property
    def is_narrowed(self) -> bool:
        """True when anything other than the whole library is being shown."""
        return bool(self.focuses) or bool(self.search.strip())

    def with_focus_toggled(self, key: str) -> "PlanFilter":
        focuses = set(self.focuses)
        focuses.symmetric_difference_update({key})
        return replace(self, focuses=frozenset(focuses))

    def with_search(self, text: str) -> "PlanFilter":
        return replace(self, search=text)

    def with_sort(self, sort: str) -> "PlanFilter":
        return replace(self, sort=sort if sort in _SORT_KEYS else "name")

    def cleared(self) -> "PlanFilter":
        return PlanFilter(sort=self.sort)


@dataclass(frozen=True, slots=True)
class PlanUsage:
    """How much a plan has actually been used, read from recorded activity."""

    sessions: int
    total_minutes: int
    last_used: date | None
    #: The most recent sessions, for the plan's own card.
    recent: tuple[Activity, ...] = ()

    @property
    def has_been_used(self) -> bool:
        return self.sessions > 0

    @property
    def average_minutes(self) -> int:
        """Average length of the sessions recorded, or 0 when there are none."""
        return round(self.total_minutes / self.sessions) if self.sessions else 0


#: What a plan that has produced nothing looks like.
NO_USAGE: Final[PlanUsage] = PlanUsage(sessions=0, total_minutes=0, last_used=None)


@dataclass(frozen=True, slots=True)
class TrainingPlan:
    """One plan: its header, its exercises in order, and its recorded use."""

    workout: Workout
    exercises: tuple[WorkoutExercise, ...]
    usage: PlanUsage

    @property
    def id(self) -> int | None:
        return self.workout.id

    @property
    def name(self) -> str:
        return self.workout.name

    @property
    def focus(self) -> str:
        return self.workout.focus

    @property
    def planned_minutes(self) -> int:
        return self.workout.planned_minutes

    @property
    def description(self) -> str:
        return self.workout.notes or ""

    @property
    def exercise_count(self) -> int:
        return len(self.exercises)

    @property
    def has_exercises(self) -> bool:
        return bool(self.exercises)


@dataclass(frozen=True, slots=True)
class LibrarySummary:
    """Totals across the plans currently shown."""

    plan_count: int
    exercise_count: int
    sessions_recorded: int
    minutes_recorded: int
    last_used: date | None

    @property
    def is_empty(self) -> bool:
        return self.plan_count == 0


@dataclass(frozen=True, slots=True)
class PlanLibrary:
    """One rendered view of the plan library."""

    filter: PlanFilter
    plans: tuple[TrainingPlan, ...]
    summary: LibrarySummary
    #: Plans stored in total, ignoring the filter. Lets the page tell "no
    #: plans yet" apart from "none match these filters".
    total_stored: int
    #: How many of the shown plans have produced at least one session.
    used_count: int

    @property
    def is_empty(self) -> bool:
        return not self.plans

    @property
    def has_plans(self) -> bool:
        return self.total_stored > 0


@dataclass(frozen=True, slots=True)
class PlanStart:
    """Everything needed to open the activity form for a plan.

    Starting a plan records an ordinary :class:`~pulse.data.models.Activity`,
    so the session lands in the one feed and the one chart. This carries the
    plan's own values into that form, and the plan's id with them, so the
    saved session can be traced back to the plan it came from.
    """

    workout_id: int
    title: str
    activity_type: str
    minutes: int
    notes: str | None = None


class TrainingService:
    """Reads and writes training plans, and reports the use they have had."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------------ reads

    def library(self, plan_filter: PlanFilter | None = None) -> PlanLibrary:
        """Build the library view for ``plan_filter`` (default: all, by name)."""
        active = plan_filter or PlanFilter()
        repository_sort = "name" if active.sort in _SORTS_APPLIED_HERE else active.sort

        workouts = self._data.workouts.list_filtered(
            focuses=sorted(active.focuses) if active.focuses else None,
            sort=repository_sort,
        )
        exercises = self._data.workout_exercises.by_workout()
        usage = self._data.activities.usage_by_workout()

        plans = [
            self._compose(workout, exercises, usage)
            for workout in workouts
            if workout.id is not None
        ]

        needle = active.search.strip().lower()
        if needle:
            plans = [plan for plan in plans if _matches(plan, needle)]

        if active.sort == "recent":
            # A plan that has never been used has no date to sort by, so it
            # sorts after every plan that has one rather than being given a
            # stand-in date.
            plans.sort(
                key=lambda plan: (
                    plan.usage.last_used is None,
                    -plan.usage.last_used.toordinal() if plan.usage.last_used else 0,
                    plan.name.lower(),
                )
            )

        library = PlanLibrary(
            filter=active,
            plans=tuple(plans),
            summary=_summarise(plans),
            total_stored=self._data.workouts.count(),
            used_count=sum(1 for plan in plans if plan.usage.has_been_used),
        )
        logger.debug(
            "Plan library: %s of %s plans (focuses=%s sort=%s)",
            len(library.plans),
            library.total_stored,
            sorted(active.focuses) or "all",
            active.sort,
        )
        return library

    def plan(self, workout_id: int) -> TrainingPlan | None:
        """One plan with its exercises and its recorded use, or ``None``."""
        workout = self._data.workouts.get(workout_id)
        if workout is None:
            return None
        return TrainingPlan(
            workout=workout,
            exercises=tuple(self._data.workout_exercises.list_for_workout(workout_id)),
            usage=self._usage_for(workout_id),
        )

    def focus_counts(self) -> dict[str, int]:
        """How many plans exist per focus, for the filter chips."""
        return self._data.workouts.focus_counts()

    def sessions_for(self, workout_id: int, limit: int | None = None) -> tuple[Activity, ...]:
        """Activities recorded from one plan, newest first."""
        return tuple(self._data.activities.list_for_workout(workout_id, limit))

    # ----------------------------------------------------------------- writes

    def save(
        self,
        workout: Workout,
        exercises: Sequence[WorkoutExercise] = (),
    ) -> TrainingPlan:
        """Create or update a plan together with its exercises.

        The header and the exercise list are written in one transaction, so a
        plan is never left holding the previous version of one and the new
        version of the other.
        """
        with self._data.db.transaction():
            if workout.id is None:
                saved = self._data.workouts.add(workout)
            else:
                saved = self._data.workouts.update(workout)
            if saved.id is None:  # pragma: no cover - the insert returns an id
                raise ValueError("A saved plan must have an id")
            stored = self._data.workout_exercises.replace_for_workout(saved.id, exercises)

        logger.info(
            "Training plan saved: %s (%s, %s exercises)",
            saved.name,
            saved.focus,
            len(stored),
        )
        return TrainingPlan(
            workout=saved,
            exercises=tuple(stored),
            usage=self._usage_for(saved.id),
        )

    def delete(self, workout_id: int) -> bool:
        """Delete a plan and its exercises. Recorded sessions are kept.

        The sessions a plan produced are records of things the student
        actually did, so they stay in the feed; the schema clears their link
        to the deleted plan rather than deleting them with it.
        """
        removed = self._data.workouts.delete(workout_id)
        if removed:
            logger.info("Training plan deleted: id=%s", workout_id)
        return removed

    # ------------------------------------------------------------- recording

    def start(self, plan: TrainingPlan) -> PlanStart | None:
        """The form values for recording a session of ``plan``.

        ``None`` when the plan has never been saved, which cannot happen from
        the library but can from a stale reference.
        """
        if plan.id is None:
            return None
        info = workout_focus(plan.focus)
        return PlanStart(
            workout_id=plan.id,
            title=plan.name,
            activity_type=info.activity_type,
            minutes=plan.planned_minutes,
            notes=None,
        )

    # ---------------------------------------------------------------- helpers

    def _compose(
        self,
        workout: Workout,
        exercises: dict[int, list[WorkoutExercise]],
        usage: dict[int, tuple[int, int, date]],
    ) -> TrainingPlan:
        workout_id = int(workout.id or 0)
        sessions, minutes, last_used = usage.get(workout_id, (0, 0, None))  # type: ignore[assignment]
        recent: tuple[Activity, ...] = ()
        if sessions:
            recent = tuple(
                self._data.activities.list_for_workout(workout_id, RECENT_SESSION_LIMIT)
            )
        return TrainingPlan(
            workout=workout,
            exercises=tuple(exercises.get(workout_id, ())),
            usage=PlanUsage(
                sessions=sessions,
                total_minutes=minutes,
                last_used=last_used,
                recent=recent,
            ),
        )

    def _usage_for(self, workout_id: int) -> PlanUsage:
        sessions = self._data.activities.list_for_workout(workout_id)
        if not sessions:
            return NO_USAGE
        return PlanUsage(
            sessions=len(sessions),
            total_minutes=sum(item.duration_minutes for item in sessions),
            last_used=max(item.occurred_on for item in sessions),
            recent=tuple(sessions[:RECENT_SESSION_LIMIT]),
        )


# --------------------------------------------------------------------- helpers


def _matches(plan: TrainingPlan, needle: str) -> bool:
    """Case-insensitive search across the text a person would search by."""
    haystacks = [plan.name, plan.description, workout_focus(plan.focus).label]
    haystacks.extend(exercise.name for exercise in plan.exercises)
    return any(needle in field.lower() for field in haystacks)


def _summarise(plans: Sequence[TrainingPlan]) -> LibrarySummary:
    dates = [plan.usage.last_used for plan in plans if plan.usage.last_used is not None]
    return LibrarySummary(
        plan_count=len(plans),
        exercise_count=sum(plan.exercise_count for plan in plans),
        sessions_recorded=sum(plan.usage.sessions for plan in plans),
        minutes_recorded=sum(plan.usage.total_minutes for plan in plans),
        last_used=max(dates) if dates else None,
    )
