"""The strength lab: the catalogue, logged sets and progression.

The point of most of these is that a measurement nobody took stays absent. A
set with no weight on it is a bodyweight set, not a zero-kilogram one, and the
difference has to survive all the way to the chart.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.core.errors import DuplicateRecordError
from pulse.data.context import DataContext
from pulse.data.models import Activity, Exercise, ExerciseSet
from pulse.services.strength_service import (
    CatalogueFilter,
    StrengthService,
)


@pytest.fixture
def service(context: DataContext) -> StrengthService:
    return StrengthService(context)


def _session(day: date, title: str = "Lower body", minutes: int = 45) -> Activity:
    return Activity(
        title=title,
        activity_type="strength",
        occurred_on=day,
        duration_minutes=minutes,
    )


def _set(name: str, number: int, *, reps: int | None = None, weight: float | None = None,
         exercise_id: int | None = None) -> ExerciseSet:
    return ExerciseSet(
        exercise_id=exercise_id,
        exercise_name=name,
        set_number=number,
        reps=reps,
        weight_kg=weight,
    )


# ----------------------------------------------------------------- catalogue


def test_an_empty_catalogue_says_it_is_empty(service: StrengthService) -> None:
    catalogue = service.catalogue()
    assert catalogue.is_empty
    assert not catalogue.has_entries
    assert catalogue.summary.exercises == 0
    assert not catalogue.summary.has_records


def test_a_name_is_unique_whatever_its_case(
    service: StrengthService, context: DataContext
) -> None:
    service.save_exercise(Exercise(name="Bench press"))
    with pytest.raises(DuplicateRecordError):
        service.save_exercise(Exercise(name="bench PRESS"))
    assert context.exercises.count() == 1


def test_renaming_onto_another_entry_is_refused(service: StrengthService) -> None:
    service.save_exercise(Exercise(name="Bench press"))
    squat = service.save_exercise(Exercise(name="Back squat"))
    with pytest.raises(DuplicateRecordError):
        service.save_exercise(squat.model_copy(update={"name": "Bench press"}))


def test_the_catalogue_narrows_by_group_and_text(service: StrengthService) -> None:
    service.save_exercise(Exercise(name="Back squat", muscle_group="legs"))
    service.save_exercise(Exercise(name="Press-up", muscle_group="push"))
    service.save_exercise(Exercise(name="Chin-up", muscle_group="pull"))

    legs = service.catalogue(CatalogueFilter(groups=frozenset({"legs"})))
    assert [entry.name for entry in legs.entries] == ["Back squat"]
    assert legs.total_stored == 3
    assert not legs.is_empty  # three are stored; these filters match one

    typed = service.catalogue(CatalogueFilter(search="up"))
    assert {entry.name for entry in typed.entries} == {"Press-up", "Chin-up"}


def test_an_unused_entry_reports_no_use_rather_than_zeroes(
    service: StrengthService,
) -> None:
    service.save_exercise(Exercise(name="Back squat"))
    entry = service.catalogue().entries[0]
    assert not entry.usage.has_been_used
    assert entry.usage.last_used is None
    assert entry.usage.heaviest_kg is None


# -------------------------------------------------------------------- sets


def test_logging_a_session_stores_the_activity_and_its_sets(
    service: StrengthService, context: DataContext, today: date
) -> None:
    squat = service.save_exercise(Exercise(name="Back squat", muscle_group="legs"))
    logged = service.log_session(
        _session(today),
        [
            _set("Back squat", 1, reps=5, weight=40.0, exercise_id=squat.id),
            _set("Back squat", 2, reps=5, weight=42.5, exercise_id=squat.id),
        ],
    )
    assert logged.activity.id is not None
    assert logged.set_count == 2
    assert logged.volume_kg == pytest.approx(5 * 40.0 + 5 * 42.5)
    assert context.activities.count() == 1
    assert context.exercise_sets.count_for_activity(logged.activity.id) == 2


def test_a_movement_not_in_the_catalogue_is_added_as_it_is_logged(
    service: StrengthService, today: date
) -> None:
    logged = service.log_session(_session(today), [_set("Farmer carry", 1, reps=1)])
    assert logged.sets[0].exercise_id is not None
    assert [entry.name for entry in service.catalogue().entries] == ["Farmer carry"]


def test_a_bodyweight_set_keeps_no_weight(
    service: StrengthService, today: date
) -> None:
    """A set with no weight is bodyweight, not nought kilograms."""
    logged = service.log_session(_session(today), [_set("Press-up", 1, reps=12)])
    assert logged.sets[0].weight_kg is None
    assert logged.sets[0].volume_kg is None
    assert logged.volume_kg is None
    assert logged.sets[0].summary == "12 reps"


def test_re_logging_a_session_replaces_its_sets_rather_than_adding_to_them(
    service: StrengthService, context: DataContext, today: date
) -> None:
    first = service.log_session(
        _session(today), [_set("Back squat", 1, reps=5, weight=40.0)]
    )
    again = service.log_session(
        first.activity,
        [
            _set("Back squat", 1, reps=5, weight=40.0),
            _set("Back squat", 2, reps=5, weight=45.0),
        ],
    )
    assert again.activity.id == first.activity.id
    assert context.activities.count() == 1
    assert again.set_count == 2


def test_deleting_a_session_takes_its_sets_with_it(
    service: StrengthService, context: DataContext, today: date
) -> None:
    logged = service.log_session(
        _session(today), [_set("Back squat", 1, reps=5, weight=40.0)]
    )
    context.activities.delete(logged.activity.id)
    assert context.exercise_sets.list_for_activity(logged.activity.id) == []
    assert service.summary().sessions == 0


def test_removing_a_catalogue_entry_keeps_the_sets_already_logged(
    service: StrengthService, context: DataContext, today: date
) -> None:
    """Tidying the catalogue must not rewrite what the student actually did."""
    squat = service.save_exercise(Exercise(name="Back squat"))
    logged = service.log_session(
        _session(today),
        [_set("Back squat", 1, reps=5, weight=40.0, exercise_id=squat.id)],
    )
    service.delete_exercise(squat.id)

    kept = context.exercise_sets.list_for_activity(logged.activity.id)
    assert len(kept) == 1
    assert kept[0].exercise_name == "Back squat"
    assert kept[0].exercise_id is None  # the link is cleared, the record is not
    assert service.summary().sessions == 1


# ------------------------------------------------------------- progression


def test_progression_gathers_each_day_and_keeps_the_heaviest_set(
    service: StrengthService, today: date
) -> None:
    squat = service.save_exercise(Exercise(name="Back squat"))
    for week, weight in enumerate((40.0, 42.5, 45.0)):
        service.log_session(
            _session(today - timedelta(weeks=2 - week)),
            [
                _set("Back squat", 1, reps=5, weight=weight, exercise_id=squat.id),
                _set("Back squat", 2, reps=5, weight=weight - 5, exercise_id=squat.id),
            ],
        )

    progression = service.progression(squat.id)
    assert progression is not None
    assert not progression.is_empty
    assert progression.has_weights
    assert [point.heaviest_kg for point in progression.points] == [40.0, 42.5, 45.0]
    assert [point.sets for point in progression.points] == [2, 2, 2]
    assert [point.reps for point in progression.points] == [10, 10, 10]
    assert progression.peak_weight_kg == 45.0
    assert progression.total_sets == 6
    # Oldest first, so the chart reads left to right.
    assert progression.points[0].day < progression.points[-1].day


def test_progression_without_weights_has_nothing_to_plot(
    service: StrengthService, today: date
) -> None:
    press = service.save_exercise(Exercise(name="Press-up"))
    service.log_session(
        _session(today), [_set("Press-up", 1, reps=12, exercise_id=press.id)]
    )
    progression = service.progression(press.id)
    assert progression is not None
    assert not progression.is_empty
    assert not progression.has_weights
    assert progression.peak_weight_kg is None


def test_progression_of_an_exercise_that_is_not_there_is_absent(
    service: StrengthService,
) -> None:
    assert service.progression(404) is None


# ----------------------------------------------------------------- ordering


def test_the_catalogue_can_be_ordered_by_what_was_logged(
    service: StrengthService, today: date
) -> None:
    rare = service.save_exercise(Exercise(name="Alpha lift"))
    often = service.save_exercise(Exercise(name="Zulu lift"))
    service.log_session(
        _session(today - timedelta(days=30)),
        [_set("Alpha lift", 1, reps=5, exercise_id=rare.id)],
    )
    service.log_session(
        _session(today),
        [
            _set("Zulu lift", number, reps=5, exercise_id=often.id)
            for number in (1, 2, 3)
        ],
    )

    by_name = service.catalogue(CatalogueFilter(sort="name"))
    assert [entry.name for entry in by_name.entries] == ["Alpha lift", "Zulu lift"]

    most = service.catalogue(CatalogueFilter(sort="most"))
    assert [entry.name for entry in most.entries] == ["Zulu lift", "Alpha lift"]

    recent = service.catalogue(CatalogueFilter(sort="recent"))
    assert [entry.name for entry in recent.entries] == ["Zulu lift", "Alpha lift"]


def test_an_entry_never_logged_sorts_last_by_recency(
    service: StrengthService, today: date
) -> None:
    """Never used is not the same as used a long time ago."""
    used = service.save_exercise(Exercise(name="Zulu lift"))
    service.save_exercise(Exercise(name="Alpha lift"))
    service.log_session(
        _session(today - timedelta(days=400)),
        [_set("Zulu lift", 1, reps=5, exercise_id=used.id)],
    )
    recent = service.catalogue(CatalogueFilter(sort="recent"))
    assert [entry.name for entry in recent.entries] == ["Zulu lift", "Alpha lift"]


# ------------------------------------------------------------------ totals


def test_the_summary_counts_only_what_was_logged(
    service: StrengthService, today: date
) -> None:
    squat = service.save_exercise(Exercise(name="Back squat"))
    service.save_exercise(Exercise(name="Never done"))
    service.log_session(
        _session(today),
        [
            _set("Back squat", 1, reps=5, weight=40.0, exercise_id=squat.id),
            _set("Back squat", 2, reps=5, exercise_id=squat.id),  # bodyweight set
        ],
    )
    summary = service.summary()
    assert summary.exercises == 2
    assert summary.sessions == 1
    assert summary.sets == 2
    # Only the set that carried both reps and a weight counts towards volume.
    assert summary.volume_kg == pytest.approx(200.0)
    assert summary.last_session == today


def test_sessions_come_back_newest_first_and_capped(
    service: StrengthService, today: date
) -> None:
    for offset in range(4):
        service.log_session(
            _session(today - timedelta(days=offset), title=f"Session {offset}"),
            [_set("Back squat", 1, reps=5)],
        )
    sessions = service.sessions(limit=2)
    assert len(sessions) == 2
    assert sessions[0].activity.occurred_on == today
    assert sessions[0].activity.occurred_on > sessions[1].activity.occurred_on


def test_a_half_written_session_is_not_left_behind(
    service: StrengthService, context: DataContext, today: date, monkeypatch
) -> None:
    """The activity and its sets land together, or neither does."""
    from pulse.core.errors import DatabaseError

    def explode(*_args: object, **_kwargs: object) -> None:
        raise DatabaseError("disk gave out")

    monkeypatch.setattr(context.exercise_sets, "replace_for_activity", explode)
    with pytest.raises(DatabaseError):
        service.log_session(_session(today), [_set("Back squat", 1, reps=5)])

    assert context.activities.count() == 0
