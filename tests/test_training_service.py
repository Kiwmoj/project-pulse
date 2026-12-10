"""The Training module's service: the plan library and the use plans have had.

This runs without Qt. The library, its filters and its usage figures are plain
Python over the repositories, which is what makes them testable at all.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.core.errors import DatabaseError, RecordNotFoundError
from pulse.data.context import DataContext
from pulse.data.models import Activity, Workout, WorkoutExercise
from pulse.services.catalog import workout_focus
from pulse.services.training_service import (
    PlanFilter,
    TrainingService,
)


@pytest.fixture
def training_service(context: DataContext) -> TrainingService:
    """Three plans: one with exercises and use, one with exercises, one bare."""
    service = TrainingService(context)
    service.save(
        Workout(
            name="Full body base",
            focus="strength",
            planned_minutes=45,
            notes="Squat, hinge, push, pull, carry.",
        ),
        [
            WorkoutExercise(
                name="Goblet squat", sets=3, reps="8-12", load_note="16 kg", rest_seconds=90
            ),
            WorkoutExercise(name="Press-up", sets=3, reps="to failure"),
        ],
    )
    service.save(
        Workout(name="Evening mobility", focus="mobility", planned_minutes=15),
        [WorkoutExercise(name="90/90 hip switch", sets=2, reps="8 each side")],
    )
    service.save(Workout(name="Easy aerobic", focus="cardio", planned_minutes=30))
    return service


def _plan_id(service: TrainingService, name: str) -> int:
    plan = next(p for p in service.library().plans if p.name == name)
    assert plan.id is not None
    return plan.id


# -------------------------------------------------------------- the library


def test_the_library_lists_every_plan_by_name(training_service: TrainingService) -> None:
    library = training_service.library()
    assert [plan.name for plan in library.plans] == [
        "Easy aerobic",
        "Evening mobility",
        "Full body base",
    ]
    assert library.total_stored == 3
    assert library.summary.exercise_count == 3


def test_exercises_come_back_in_the_order_they_were_written(
    training_service: TrainingService,
) -> None:
    plan = training_service.plan(_plan_id(training_service, "Full body base"))
    assert plan is not None
    assert [exercise.name for exercise in plan.exercises] == ["Goblet squat", "Press-up"]
    assert [exercise.position for exercise in plan.exercises] == [0, 1]


def test_the_library_filters_by_focus(training_service: TrainingService) -> None:
    library = training_service.library(PlanFilter().with_focus_toggled("mobility"))
    assert [plan.name for plan in library.plans] == ["Evening mobility"]
    assert library.total_stored == 3, "the filter narrows the view, not the library"


def test_focus_counts_only_report_focuses_that_exist(
    training_service: TrainingService,
) -> None:
    counts = training_service.focus_counts()
    assert counts == {"strength": 1, "mobility": 1, "cardio": 1}
    assert "recovery" not in counts, "a focus with no plans is absent, not zero"


def test_search_matches_the_name_description_and_exercises(
    training_service: TrainingService,
) -> None:
    by_name = training_service.library(PlanFilter().with_search("mobility"))
    assert [plan.name for plan in by_name.plans] == ["Evening mobility"]

    by_description = training_service.library(PlanFilter().with_search("carry"))
    assert [plan.name for plan in by_description.plans] == ["Full body base"]

    by_exercise = training_service.library(PlanFilter().with_search("goblet"))
    assert [plan.name for plan in by_exercise.plans] == ["Full body base"]


def test_the_library_distinguishes_no_plans_from_no_matches(
    tmp_path, training_service: TrainingService
) -> None:
    from pulse.data.database import Database
    from pulse.data.migrations import migrate

    fresh = Database(tmp_path / "blank.db")
    fresh.connect()
    migrate(fresh)
    empty = TrainingService(DataContext(fresh)).library()
    assert not empty.has_plans and empty.is_empty
    fresh.close()

    narrowed = training_service.library(PlanFilter().with_search("zzzz"))
    assert narrowed.has_plans, "the library is not empty"
    assert narrowed.is_empty, "but nothing matches"
    assert narrowed.total_stored == 3


def test_an_unknown_sort_falls_back_to_name(training_service: TrainingService) -> None:
    assert PlanFilter().with_sort("nonsense").sort == "name"


def test_clearing_a_filter_keeps_the_chosen_order(training_service: TrainingService) -> None:
    narrowed = PlanFilter().with_sort("longest").with_search("mobility")
    assert narrowed.is_narrowed
    cleared = narrowed.cleared()
    assert cleared.sort == "longest" and not cleared.is_narrowed


def test_longest_sorts_by_the_target_duration(training_service: TrainingService) -> None:
    library = training_service.library(PlanFilter().with_sort("longest"))
    assert [plan.planned_minutes for plan in library.plans] == [45, 30, 15]


# ------------------------------------------------------------------- usage


def test_a_plan_with_no_sessions_reports_no_use(training_service: TrainingService) -> None:
    plan = training_service.plan(_plan_id(training_service, "Easy aerobic"))
    assert plan is not None
    assert not plan.usage.has_been_used
    assert plan.usage.sessions == 0
    assert plan.usage.last_used is None
    assert plan.usage.average_minutes == 0, "no sessions means no average, not a guess"


def test_use_is_counted_from_the_activities_the_plan_produced(
    training_service: TrainingService, context: DataContext, today: date
) -> None:
    plan_id = _plan_id(training_service, "Full body base")
    context.activities.add_many(
        [
            Activity(
                title="Full body base",
                activity_type="strength",
                occurred_on=today,
                duration_minutes=50,
                workout_id=plan_id,
            ),
            Activity(
                title="Full body base",
                activity_type="strength",
                occurred_on=today - timedelta(days=3),
                duration_minutes=40,
                workout_id=plan_id,
            ),
            # An activity recorded on its own must not count towards any plan.
            Activity(
                title="Walk home",
                activity_type="walk",
                occurred_on=today,
                duration_minutes=20,
            ),
        ]
    )

    plan = training_service.plan(plan_id)
    assert plan is not None
    assert plan.usage.sessions == 2
    assert plan.usage.total_minutes == 90
    assert plan.usage.average_minutes == 45
    assert plan.usage.last_used == today

    library = training_service.library()
    assert library.used_count == 1, "only one of the three plans has been used"
    assert library.summary.sessions_recorded == 2
    assert library.summary.minutes_recorded == 90
    assert library.summary.last_used == today


def test_recently_used_sorts_unused_plans_last(
    training_service: TrainingService, context: DataContext, today: date
) -> None:
    strength = _plan_id(training_service, "Full body base")
    mobility = _plan_id(training_service, "Evening mobility")
    context.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=today - timedelta(days=5),
            duration_minutes=45,
            workout_id=strength,
        )
    )
    context.activities.add(
        Activity(
            title="Evening mobility",
            activity_type="mobility",
            occurred_on=today,
            duration_minutes=15,
            workout_id=mobility,
        )
    )

    library = training_service.library(PlanFilter().with_sort("recent"))
    assert [plan.name for plan in library.plans] == [
        "Evening mobility",
        "Full body base",
        "Easy aerobic",
    ]


def test_a_plan_card_only_lists_sessions_that_exist(
    training_service: TrainingService, context: DataContext, today: date
) -> None:
    plan_id = _plan_id(training_service, "Evening mobility")
    for offset in range(5):
        context.activities.add(
            Activity(
                title="Evening mobility",
                activity_type="mobility",
                occurred_on=today - timedelta(days=offset),
                duration_minutes=15,
                workout_id=plan_id,
            )
        )
    plan = training_service.plan(plan_id)
    assert plan is not None
    assert plan.usage.sessions == 5
    assert len(plan.usage.recent) == 3, "the card lists the most recent few"
    assert [item.occurred_on for item in plan.usage.recent] == [
        today,
        today - timedelta(days=1),
        today - timedelta(days=2),
    ]


# ------------------------------------------------------------------ writes


def test_saving_a_plan_stores_its_exercises_in_order(context: DataContext) -> None:
    service = TrainingService(context)
    plan = service.save(
        Workout(name="Hill repeats", focus="cardio", planned_minutes=35),
        [
            WorkoutExercise(name="Warm-up jog", reps="10 min"),
            WorkoutExercise(name="Hill effort", sets=6, reps="60 s", rest_seconds=120),
            WorkoutExercise(name="Cool-down", reps="10 min"),
        ],
    )
    assert plan.id is not None
    assert [e.name for e in plan.exercises] == ["Warm-up jog", "Hill effort", "Cool-down"]
    assert [e.position for e in plan.exercises] == [0, 1, 2]
    assert context.workout_exercises.count_for_workout(plan.id) == 3


def test_editing_a_plan_replaces_its_exercise_list(
    training_service: TrainingService, context: DataContext
) -> None:
    plan_id = _plan_id(training_service, "Full body base")
    plan = training_service.plan(plan_id)
    assert plan is not None

    updated = training_service.save(
        plan.workout.model_copy(update={"name": "Full body A", "planned_minutes": 50}),
        [WorkoutExercise(name="Front squat", sets=5, reps="5")],
    )
    assert updated.name == "Full body A"
    assert updated.planned_minutes == 50
    assert [e.name for e in updated.exercises] == ["Front squat"]
    assert context.workout_exercises.count_for_workout(plan_id) == 1
    assert context.workouts.count() == 3, "editing does not create a second plan"


def test_a_plan_may_hold_no_exercises_at_all(context: DataContext) -> None:
    service = TrainingService(context)
    plan = service.save(Workout(name="Swim", focus="cardio", planned_minutes=40))
    assert plan.exercise_count == 0
    assert not plan.has_exercises


def test_a_failed_exercise_write_leaves_the_plan_as_it_was(
    training_service: TrainingService, context: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The header and the exercises are saved together or not at all."""
    plan_id = _plan_id(training_service, "Full body base")
    plan = training_service.plan(plan_id)
    assert plan is not None

    def explode(*_args: object, **_kwargs: object) -> None:
        raise DatabaseError("storage is unavailable")

    monkeypatch.setattr(context.workout_exercises, "replace_for_workout", explode)

    with pytest.raises(DatabaseError):
        training_service.save(
            plan.workout.model_copy(update={"name": "Renamed"}),
            [WorkoutExercise(name="Front squat")],
        )

    unchanged = training_service.plan(plan_id)
    assert unchanged is not None
    assert unchanged.name == "Full body base", "the rename must have been rolled back"
    assert [e.name for e in unchanged.exercises] == ["Goblet squat", "Press-up"]


def test_updating_a_plan_that_no_longer_exists_is_refused(context: DataContext) -> None:
    service = TrainingService(context)
    with pytest.raises(RecordNotFoundError):
        service.save(Workout(id=404, name="Ghost", focus="general"))


# ----------------------------------------------------------------- deleting


def test_deleting_a_plan_takes_its_exercises_with_it(
    training_service: TrainingService, context: DataContext
) -> None:
    plan_id = _plan_id(training_service, "Full body base")
    assert training_service.delete(plan_id) is True
    assert training_service.plan(plan_id) is None
    assert context.workout_exercises.count_for_workout(plan_id) == 0
    assert context.workouts.count() == 2


def test_deleting_a_plan_keeps_the_sessions_it_produced(
    training_service: TrainingService, context: DataContext, today: date
) -> None:
    """A recorded session happened; deleting the plan must not erase it."""
    plan_id = _plan_id(training_service, "Full body base")
    session = context.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=today,
            duration_minutes=45,
            workout_id=plan_id,
        )
    )
    assert session.id is not None

    assert training_service.delete(plan_id) is True

    kept = context.activities.get(session.id)
    assert kept is not None, "the session must still be in the history"
    assert kept.duration_minutes == 45
    assert kept.workout_id is None, "its link to the deleted plan is cleared"


def test_deleting_a_plan_that_is_not_there_reports_so(
    training_service: TrainingService,
) -> None:
    assert training_service.delete(999) is False


# ---------------------------------------------------------------- recording


def test_starting_a_plan_describes_the_activity_it_will_record(
    training_service: TrainingService,
) -> None:
    plan = training_service.plan(_plan_id(training_service, "Full body base"))
    assert plan is not None

    start = training_service.start(plan)
    assert start is not None
    assert start.workout_id == plan.id
    assert start.title == "Full body base"
    assert start.minutes == 45, "the plan's own target is the starting point"
    assert start.activity_type == workout_focus("strength").activity_type == "strength"


def test_every_focus_maps_to_a_recordable_activity_type() -> None:
    from pulse.data.models import ActivityType
    from pulse.services.catalog import WORKOUT_FOCUSES
    from typing import get_args

    valid = set(get_args(ActivityType))
    for info in WORKOUT_FOCUSES:
        assert info.activity_type in valid, info.key


def test_sessions_for_returns_only_that_plans_sessions(
    training_service: TrainingService, context: DataContext, today: date
) -> None:
    strength = _plan_id(training_service, "Full body base")
    mobility = _plan_id(training_service, "Evening mobility")
    context.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=today,
            duration_minutes=45,
            workout_id=strength,
        )
    )
    context.activities.add(
        Activity(
            title="Evening mobility",
            activity_type="mobility",
            occurred_on=today,
            duration_minutes=15,
            workout_id=mobility,
        )
    )
    assert [a.title for a in training_service.sessions_for(strength)] == ["Full body base"]
    assert [a.title for a in training_service.sessions_for(mobility)] == ["Evening mobility"]


# ------------------------------------------------------------------- models


def test_an_exercise_only_describes_what_it_was_given() -> None:
    bare = WorkoutExercise(name="Easy spin")
    assert bare.prescription == ""
    assert bare.rest_label == ""
    assert bare.detail() == "", "nothing was prescribed, so nothing is shown"

    full = WorkoutExercise(
        name="Goblet squat", sets=3, reps="8-12", load_note="16 kg", rest_seconds=90
    )
    assert full.prescription == "3 x 8-12"
    assert full.rest_label == "90 s"
    assert "16 kg" in full.detail() and "rest" in full.detail()

    sets_only = WorkoutExercise(name="Carry", sets=1)
    assert sets_only.prescription == "1 set"

    reps_only = WorkoutExercise(name="Plank", reps="45 s")
    assert reps_only.prescription == "45 s"


def test_rest_is_shown_in_whichever_unit_reads_properly() -> None:
    assert WorkoutExercise(name="A", rest_seconds=45).rest_label == "45 s"
    assert WorkoutExercise(name="A", rest_seconds=120).rest_label == "2 min"
    assert WorkoutExercise(name="A", rest_seconds=90).rest_label == "90 s"
    assert WorkoutExercise(name="A", rest_seconds=0).rest_label == "0 s"
    assert WorkoutExercise(name="A").rest_label == ""


def test_an_exercise_refuses_a_blank_name() -> None:
    with pytest.raises(ValueError):
        WorkoutExercise(name="   ")


def test_an_exercise_refuses_zero_sets() -> None:
    with pytest.raises(ValueError):
        WorkoutExercise(name="Squat", sets=0)


def test_an_exercise_cannot_be_saved_without_its_plan(context: DataContext) -> None:
    with pytest.raises(RecordNotFoundError):
        context.workout_exercises.add(WorkoutExercise(name="Orphan"))


def test_the_database_refuses_an_exercise_pointing_at_no_plan(context: DataContext) -> None:
    """The foreign key is real, not decorative."""
    with pytest.raises(DatabaseError):
        context.workout_exercises.add(
            WorkoutExercise(workout_id=4242, name="Nowhere")
        )
