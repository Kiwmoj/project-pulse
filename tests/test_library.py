"""The movements and plans Pulse ships with.

The library is the one part of the application that arrives with content
nobody recorded, so the rules around it are about not treading on what the
student does with it afterwards.
"""

from __future__ import annotations

import pytest

from pulse.data.context import DataContext
from pulse.data.library import (
    EXERCISES,
    LIBRARY_VERSION,
    PLANS,
    ensure_library,
    install_library,
)
from pulse.data.models import Exercise, MuscleGroup, Workout, WorkoutFocus
from pulse.services.settings_service import SettingKeys

VALID_GROUPS = set(MuscleGroup.__args__)  # type: ignore[attr-defined]
VALID_FOCUSES = set(WorkoutFocus.__args__)  # type: ignore[attr-defined]


# ------------------------------------------------------------- the catalogue


def test_no_movement_is_listed_twice() -> None:
    """The schema makes a name unique whatever its case, so the file must be."""
    names = [entry.name.casefold() for entry in EXERCISES]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    assert duplicates == []
    assert len(EXERCISES) > 200, "the library should be broad enough to be useful"


def test_every_movement_uses_a_group_the_application_knows() -> None:
    unknown = sorted({e.muscle_group for e in EXERCISES} - VALID_GROUPS)
    assert unknown == []


def test_every_movement_says_what_it_needs() -> None:
    """Equipment is what makes the catalogue searchable at a school gym."""
    for entry in EXERCISES:
        assert entry.equipment, entry.name
        assert len(entry.equipment) <= 60


def test_every_group_is_represented() -> None:
    """A catalogue with no pulling movements is not a catalogue."""
    covered = {entry.muscle_group for entry in EXERCISES}
    assert covered == VALID_GROUPS


def test_the_catalogue_passes_the_models_it_will_be_stored_as() -> None:
    for entry in EXERCISES:
        Exercise(
            name=entry.name,
            muscle_group=entry.muscle_group,  # type: ignore[arg-type]
            equipment=entry.equipment,
        )


# ------------------------------------------------------------------ the plans


def test_every_plan_step_names_a_movement_in_the_catalogue() -> None:
    """A plan that names something the catalogue does not have cannot be
    linked to it, and the progression chart then has nothing to follow."""
    catalogue = {entry.name for entry in EXERCISES}
    dangling = sorted({step.name for plan in PLANS for step in plan.steps} - catalogue)
    assert dangling == []


def test_plans_are_named_once_and_shaped_properly() -> None:
    names = [plan.name.casefold() for plan in PLANS]
    assert sorted(names) == sorted(set(names))
    for plan in PLANS:
        assert plan.focus in VALID_FOCUSES, plan.name
        assert plan.steps, f"{plan.name} has no movements in it"
        Workout(
            name=plan.name,
            focus=plan.focus,  # type: ignore[arg-type]
            planned_minutes=plan.planned_minutes,
            notes=plan.notes or None,
        )


def test_the_plans_cover_more_than_lifting() -> None:
    """A week has easy days in it, so the shipped plans do too."""
    focuses = {plan.focus for plan in PLANS}
    assert {"strength", "cardio", "mobility", "recovery"} <= focuses


# -------------------------------------------------------------- installing it


def test_installing_fills_an_empty_database(context: DataContext) -> None:
    result = install_library(context)

    assert result.exercises_added == len(EXERCISES)
    assert result.plans_added == len(PLANS)
    assert context.db.row_count("exercises") == len(EXERCISES)
    assert context.db.row_count("workouts") == len(PLANS)


def test_every_plan_row_points_at_its_catalogue_entry(context: DataContext) -> None:
    """Pointing at the entry rather than spelling it the same way is what
    makes "how has my squat gone" a question with an answer."""
    install_library(context)

    rows = context.db.query_all("SELECT name, exercise_id FROM workout_exercises")
    assert rows
    assert all(row["exercise_id"] is not None for row in rows)


def test_installing_twice_adds_nothing_the_second_time(context: DataContext) -> None:
    install_library(context)
    again = install_library(context)

    assert again.added_anything is False
    assert again.exercises_skipped == len(EXERCISES)
    assert again.plans_skipped == len(PLANS)
    assert context.db.row_count("exercises") == len(EXERCISES)
    assert "already here" in again.summary


def test_installing_never_touches_what_the_student_wrote(
    context: DataContext,
) -> None:
    """A movement they renamed, re-grouped or annotated stays as they left it."""
    mine = context.exercises.add(
        Exercise(
            name="Push-up",
            muscle_group="core",
            equipment="My own note",
            notes="The way my coach does them",
        )
    )

    install_library(context)

    kept = context.exercises.get(mine.id)
    assert kept is not None
    assert kept.muscle_group == "core"
    assert kept.equipment == "My own note"
    assert kept.notes == "The way my coach does them"
    names = [e.name.casefold() for e in context.exercises.list_all()]
    assert names.count("push-up") == 1


def test_a_plan_of_their_own_with_a_shipped_name_is_left_alone(
    context: DataContext,
) -> None:
    mine = context.workouts.add(
        Workout(name="Leg day", focus="mobility", planned_minutes=11, notes="Mine")
    )

    result = install_library(context)

    kept = context.workouts.get(mine.id)
    assert kept is not None and kept.planned_minutes == 11 and kept.notes == "Mine"
    assert result.plans_added == len(PLANS) - 1
    assert result.plans_skipped == 1


# ------------------------------------------------------- when it is installed


def test_a_first_start_arrives_with_the_library(context: DataContext) -> None:
    installed = ensure_library(context)

    assert installed is not None and installed.added_anything
    assert context.settings.get(SettingKeys.LIBRARY) == LIBRARY_VERSION


def test_a_second_start_adds_nothing(context: DataContext) -> None:
    ensure_library(context)
    assert ensure_library(context) is None


def test_a_movement_deleted_on_purpose_does_not_come_back(
    context: DataContext,
) -> None:
    """Deleting is a decision, not an accident to be corrected at the next start."""
    ensure_library(context)
    victim = context.exercises.list_all()[0]
    context.exercises.delete(victim.id)

    assert ensure_library(context) is None
    assert context.exercises.by_name(victim.name) is None


def test_a_database_with_its_own_catalogue_is_left_as_it_is(
    context: DataContext,
) -> None:
    """Updating Pulse must not tip 249 movements into a catalogue someone
    has already curated."""
    context.exercises.add(Exercise(name="Trap bar jump", muscle_group="legs"))

    assert ensure_library(context) is None
    assert context.db.row_count("exercises") == 1
    # The question is recorded as asked, so it is not asked again at every start.
    assert context.settings.get(SettingKeys.LIBRARY) == LIBRARY_VERSION


def test_the_library_can_still_be_asked_for_afterwards(context: DataContext) -> None:
    """The automatic install is skipped, but the button is not taken away."""
    context.exercises.add(Exercise(name="Trap bar jump", muscle_group="legs"))
    ensure_library(context)

    result = install_library(context)

    assert result.exercises_added == len(EXERCISES)
    assert context.exercises.by_name("Trap bar jump") is not None
