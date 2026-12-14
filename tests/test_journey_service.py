"""The Personal Journey and the personal records.

The journey is a list of things that happened, so the tests are mostly about
provenance: every entry has to be dated from the record that produced it and
say which record that was. The records are personal bests against the
student's own history, so the tests are mostly about what is absent - there
is nothing here that compares one student with another.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import (
    Achievement,
    Activity,
    ExerciseSet,
    FocusSession,
    JournalEntry,
    LevelMilestone,
    Quest,
)
from pulse.services.journey_service import (
    ACHIEVEMENT,
    ACTIVITY,
    JOURNAL,
    LEVEL,
    QUEST,
    STUDY,
    TRAINING,
    JourneyService,
)

TODAY = date(2026, 3, 11)


@pytest.fixture
def journey(context: DataContext) -> JourneyService:
    return JourneyService(context)


def _activity(context: DataContext, **fields) -> Activity:
    defaults = {
        "title": "Evening run",
        "activity_type": "run",
        "occurred_on": TODAY,
        "duration_minutes": 40,
    }
    defaults.update(fields)
    return context.activities.add(Activity(**defaults))


def _focus(context: DataContext, *, day: date = TODAY, minutes: int = 25, subject=None):
    return context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=minutes,
            focus_seconds=minutes * 60,
            subject=subject,
            status="finished",
        )
    )


# ------------------------------------------------------------------ sources


def test_an_activity_becomes_a_dated_entry_that_says_what_it_was(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, distance_km=6.2)

    event = journey.all_events()[0]

    assert event.day == TODAY
    assert event.kind == ACTIVITY
    assert event.title == "Evening run"
    assert "Run" in event.detail
    assert "40 min" in event.detail
    assert "6.2 km" in event.detail


def test_a_session_with_sets_logged_is_training_rather_than_activity(
    journey: JourneyService, context: DataContext
) -> None:
    activity = _activity(context, title="Lower body", activity_type="strength")
    squat = context.exercises.ensure("Goblet squat")
    context.exercise_sets.replace_for_activity(
        activity.id or 0,
        [
            ExerciseSet(
                exercise_id=squat.id,
                exercise_name=squat.name,
                position=0,
                reps=8,
                weight_kg=20.0,
            )
        ],
    )

    assert journey.all_events()[0].kind == TRAINING


def test_focus_sessions_appear_under_the_subject_they_were_run_for(
    journey: JourneyService, context: DataContext
) -> None:
    _focus(context, minutes=50, subject="Physics")

    event = journey.all_events()[0]

    assert event.kind == STUDY
    assert event.title == "Physics"
    assert event.detail == "50 min of focus"


def test_a_focus_session_with_no_time_on_it_is_not_in_the_journey(
    journey: JourneyService, context: DataContext
) -> None:
    context.focus.start(
        FocusSession(
            occurred_on=TODAY,
            started_at=f"{TODAY.isoformat()}T16:00:00",
            planned_minutes=25,
            focus_seconds=0,
            status="stopped",
        )
    )

    assert journey.all_events() == ()


def test_achievements_quests_journal_and_levels_all_reach_the_journey(
    journey: JourneyService, context: DataContext
) -> None:
    context.achievements.add(
        Achievement(
            code="first_steps",
            title="First Steps",
            description="Record your first activity.",
            category="movement",
        )
    )
    context.achievements.unlock("first_steps", achieved_on=TODAY)
    quest = context.quests.add(
        Quest(title="Three walks", detail="Walk three times this week.")
    )
    context.quests.set_status(
        quest.id or 0, "completed", completed_at=f"{TODAY.isoformat()}T18:00:00"
    )
    context.journal.add(
        JournalEntry(entry_date=TODAY, title="Felt good", body="Easy legs.")
    )
    context.levels.record(LevelMilestone(level=2, reached_on=TODAY, total_xp=90))

    kinds = {event.kind for event in journey.all_events()}

    assert kinds == {ACHIEVEMENT, QUEST, JOURNAL, LEVEL}


def test_an_unfinished_quest_is_not_in_the_journey(
    journey: JourneyService, context: DataContext
) -> None:
    context.quests.add(Quest(title="Three walks", status="active"))

    assert journey.all_events() == ()


def test_a_milestone_entry_says_it_is_one(
    journey: JourneyService, context: DataContext
) -> None:
    context.journal.add(
        JournalEntry(
            entry_date=TODAY, title="First 10k", body="No stopping.", is_milestone=True
        )
    )

    assert journey.all_events()[0].detail == "Marked as a milestone"


# ------------------------------------------------------------------ ordering


def test_the_journey_runs_newest_first(
    journey: JourneyService, context: DataContext
) -> None:
    for offset in (0, 5, 2):
        _activity(context, occurred_on=TODAY - timedelta(days=offset))

    days = [event.day for event in journey.all_events()]

    assert days == sorted(days, reverse=True)


def test_a_level_outranks_an_activity_on_the_same_day(
    journey: JourneyService, context: DataContext
) -> None:
    """What was reached that day reads before what was done to reach it."""
    _activity(context)
    context.levels.record(LevelMilestone(level=2, reached_on=TODAY, total_xp=90))

    assert journey.all_events()[0].kind == LEVEL


def test_events_are_grouped_into_months_newest_month_first(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, occurred_on=date(2026, 3, 2))
    _activity(context, occurred_on=date(2026, 1, 20))

    months = journey.months(journey.all_events())

    assert [month.label for month in months] == ["March 2026", "January 2026"]
    assert months[0].summary == "1 entry"


# ----------------------------------------------------------------- filtering


def test_filtering_by_category_narrows_the_list_and_nothing_else(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context)
    _focus(context)

    everything = journey.all_events()
    study_only = journey.events(kinds=[STUDY], today=TODAY)

    assert len(everything) == 2
    assert [event.kind for event in study_only] == [STUDY]
    assert journey.counts() == ((ACTIVITY, 1), (STUDY, 1))


def test_filtering_by_date_counts_back_from_today(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, occurred_on=TODAY)
    _activity(context, occurred_on=TODAY - timedelta(days=100))

    assert len(journey.events(period="90", today=TODAY)) == 1
    assert len(journey.events(period="all", today=TODAY)) == 2


def test_this_year_starts_at_the_first_of_january(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, occurred_on=date(2026, 1, 1))
    _activity(context, occurred_on=date(2025, 12, 31))

    assert len(journey.events(period="year", today=TODAY)) == 1


def test_the_counts_are_of_everything_even_while_a_filter_is_on(
    journey: JourneyService, context: DataContext
) -> None:
    """The chips have to say how many exist, not how many survived."""
    _activity(context)
    _focus(context)

    overview = journey.overview(kinds=[STUDY], today=TODAY)

    assert overview.total_events == 2
    assert overview.shown == 1
    assert dict(overview.counts)[ACTIVITY] == 1


def test_an_overview_knows_when_the_filters_emptied_the_list(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context)

    overview = journey.overview(kinds=[QUEST], today=TODAY)

    assert overview.filtered_out
    assert not overview.is_empty


def test_an_empty_database_is_empty_rather_than_filtered(
    journey: JourneyService,
) -> None:
    overview = journey.overview(today=TODAY)

    assert overview.is_empty
    assert not overview.filtered_out


# ------------------------------------------------------------------ records


def test_the_longest_session_names_the_day_it_happened(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, duration_minutes=30)
    _activity(
        context,
        title="Football practice",
        activity_type="sport",
        duration_minutes=75,
        occurred_on=TODAY - timedelta(days=3),
    )

    records = {record.key: record for record in journey.records()}

    assert records["longest_session"].value == "1 h 15 min"
    assert records["longest_session"].detail == "Football practice"
    assert records["longest_session"].day == TODAY - timedelta(days=3)


def test_the_furthest_distance_is_the_furthest_one_recorded(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, distance_km=6.2)
    _activity(context, title="Long run", distance_km=10.4)

    records = {record.key: record for record in journey.records()}

    assert records["furthest"].value == "10.4 km"


def test_the_busiest_week_counts_the_week_rather_than_a_streak(
    journey: JourneyService, context: DataContext
) -> None:
    monday = date(2026, 3, 9)
    for offset in range(3):
        _activity(context, occurred_on=monday + timedelta(days=offset), duration_minutes=30)
    _activity(context, occurred_on=monday - timedelta(days=7), duration_minutes=20)

    records = {record.key: record for record in journey.records()}
    busiest = records["busiest_week"]

    assert busiest.value == "1 h 30 min"
    assert "3 days with something recorded" in busiest.detail
    assert "streak" not in busiest.detail.lower()


def test_a_record_needs_a_record_behind_it(journey: JourneyService) -> None:
    assert journey.records() == ()
    assert journey.exercise_records() == ()


def test_the_exercise_record_is_the_heaviest_set_that_was_logged(
    journey: JourneyService, context: DataContext
) -> None:
    squat = context.exercises.ensure("Goblet squat")
    for index, (day, weight) in enumerate(
        ((TODAY - timedelta(days=7), 16.0), (TODAY, 20.0))
    ):
        activity = _activity(context, activity_type="strength", occurred_on=day)
        context.exercise_sets.replace_for_activity(
            activity.id or 0,
            [
                ExerciseSet(
                    exercise_id=squat.id,
                    exercise_name=squat.name,
                    position=index,
                    reps=8,
                    weight_kg=weight,
                )
            ],
        )

    record = journey.exercise_records()[0]

    assert record.label == "Goblet squat"
    assert record.value == "20 kg"
    assert record.detail == "heaviest set logged"
    assert record.day == TODAY


def test_a_movement_logged_without_weights_reports_its_sets_instead(
    journey: JourneyService, context: DataContext
) -> None:
    """Printing 0 kg would be inventing a figure nobody recorded."""
    activity = _activity(context, activity_type="strength")
    press = context.exercises.ensure("Press-up")
    context.exercise_sets.replace_for_activity(
        activity.id or 0,
        [
            ExerciseSet(
                exercise_id=press.id, exercise_name=press.name, position=index, reps=12
            )
            for index in range(3)
        ],
    )

    record = journey.exercise_records()[0]

    assert record.value == "3 sets"
    assert record.detail == "no weights logged"
    assert "kg" not in record.value


def test_no_record_ranks_the_student_against_anybody_else(
    journey: JourneyService, context: DataContext
) -> None:
    _activity(context, distance_km=6.2)
    _focus(context)

    for record in journey.records():
        for forbidden in ("percentile", "rank", "average", "others", "compared"):
            assert forbidden not in record.label.lower()
            assert forbidden not in record.detail.lower()
        assert not hasattr(record, "percentile")
