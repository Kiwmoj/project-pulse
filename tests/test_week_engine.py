"""The adaptive week engine: what it suggests, and what it refuses to.

Every rule here reads one more part of the student's week - the timetable,
what is due, how much studying has been recorded, and what they said about
today. The tests that matter most are the ones about restraint: a day the
student has called heavy produces one suggestion, not four, and nothing is
ever placed on top of a lesson or an examination.
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import (
    Activity,
    Assessment,
    CheckIn,
    FocusSession,
    SchoolScheduleEntry,
)
from pulse.services.recommendation_service import (
    EASY_MINUTES,
    STUDY_BREAK_MINUTES,
    RecommendationService,
)

MONDAY = date(2026, 3, 16)
SATURDAY = date(2026, 3, 14)


@pytest.fixture
def engine(context: DataContext) -> RecommendationService:
    return RecommendationService(context)


def _rules(suggestions) -> list[str]:
    return [item.rule for item in suggestions]


def _lesson(context: DataContext, title: str, start: time, end: time, *, weekday: int = 0):
    return context.schedule.add(
        SchoolScheduleEntry(
            title=title, day_of_week=weekday, start_time=start, end_time=end
        )
    )


def _school_day(context: DataContext) -> None:
    """Six hours of lessons: a day the timetable has already filled."""
    for hour in (9, 11, 13, 15):
        _lesson(context, f"Lesson at {hour}", time(hour, 0), time(hour + 1, 30))


def _history(context: DataContext, *, days_ago: int = 2, minutes: int = 35) -> None:
    context.activities.add(
        Activity(
            title="Evening run",
            activity_type="run",
            occurred_on=MONDAY - timedelta(days=days_ago),
            duration_minutes=minutes,
        )
    )


# ------------------------------------------------------- the check-in wins


def test_a_check_in_that_asks_for_an_easy_day_is_the_only_suggestion(
    engine: RecommendationService, context: DataContext
) -> None:
    """Offering three more ideas under "take it easy" argues with the student."""
    _school_day(context)
    _history(context, days_ago=6)
    context.checkins.save(CheckIn(entry_date=MONDAY, energy=2, soreness=4))

    suggestions = engine.suggestions(reference=MONDAY, now=time(8, 0))

    assert _rules(suggestions) == ["recovery_checkin"]
    only = suggestions[0]
    assert only.minutes == 0
    assert only.duration_label == "Rest"
    assert only.actionable is False
    assert "your energy 2 of 5 and your soreness 4 of 5" in only.reason
    assert "no streak to break" in only.reason


def test_a_good_check_in_does_not_silence_the_engine(
    engine: RecommendationService, context: DataContext
) -> None:
    _school_day(context)
    _history(context)
    context.checkins.save(CheckIn(entry_date=MONDAY, energy=5, sleep_quality=4, soreness=1))

    assert "recovery_checkin" not in _rules(engine.suggestions(reference=MONDAY, now=time(8, 0)))


def test_the_rest_suggestion_names_only_what_was_actually_said(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    context.checkins.save(CheckIn(entry_date=MONDAY, sleep_quality=1))

    suggestion = engine.suggestions(reference=MONDAY, now=time(8, 0))[0]

    assert suggestion.reason.count("of 5") == 1
    assert "your sleep 1 of 5" in suggestion.reason


# ------------------------------------------------------------- a busy day


def test_a_busy_day_earns_a_short_walk_and_the_numbers_behind_it(
    engine: RecommendationService, context: DataContext
) -> None:
    _school_day(context)
    _history(context)

    suggestions = engine.suggestions(reference=MONDAY, now=time(7, 0))
    walk = next(item for item in suggestions if item.rule == "busy_day")

    assert walk.minutes == EASY_MINUTES
    assert "6 h timetabled across 4 entries" in walk.reason
    assert "resting instead is a perfectly good answer" in walk.reason


def test_a_busy_day_silences_the_rules_that_push_volume(
    engine: RecommendationService, context: DataContext
) -> None:
    """"You are behind last week" is true and useless on a six-hour day."""
    _school_day(context)
    _history(context, days_ago=9)

    rules = _rules(engine.suggestions(reference=MONDAY, now=time(7, 0)))

    assert "lapsed" not in rules
    assert "behind_week" not in rules


def test_a_quiet_school_day_still_gets_the_ordinary_rules(
    engine: RecommendationService, context: DataContext
) -> None:
    _lesson(context, "Single lesson", time(9, 0), time(10, 0))
    _history(context, days_ago=9)

    rules = _rules(engine.suggestions(reference=MONDAY, now=time(7, 0)))

    assert "busy_day" not in rules
    assert "lapsed" in rules


# --------------------------------------------------------- what is coming


def test_an_exam_tomorrow_is_answered_with_something_short(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    context.assessments.add(
        Assessment(title="Physics paper 2", kind="exam", due_on=MONDAY + timedelta(days=1))
    )

    suggestion = next(
        item
        for item in engine.suggestions(reference=MONDAY, now=time(8, 0))
        if item.rule == "before_exam"
    )

    assert suggestion.minutes == EASY_MINUTES
    assert "Physics paper 2 is tomorrow" in suggestion.reason
    assert "not the week to add to the load" in suggestion.reason


def test_an_exam_next_month_changes_nothing_today(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    context.assessments.add(
        Assessment(title="Summer exam", kind="exam", due_on=MONDAY + timedelta(days=40))
    )

    assert "before_exam" not in _rules(engine.suggestions(reference=MONDAY, now=time(8, 0)))


def test_nothing_is_suggested_on_top_of_a_lesson(
    engine: RecommendationService, context: DataContext
) -> None:
    _school_day(context)
    _history(context)

    for suggestion in engine.suggestions(reference=MONDAY, now=time(7, 0)):
        if suggestion.start is None:
            continue
        for entry in context.schedule.list_for_day(MONDAY.weekday()):
            assert not (
                suggestion.start < entry.end_time
                and (suggestion.end or time(23, 59)) > entry.start_time
            ), f"{suggestion.rule} lands on {entry.title}"


def test_nothing_is_suggested_during_an_examination(
    engine: RecommendationService, context: DataContext
) -> None:
    """An exam is a commitment too, even though it is not a normal week."""
    _history(context)
    context.assessments.add(
        Assessment(
            title="Maths paper 1",
            kind="exam",
            due_on=MONDAY,
            start_time=time(9, 0),
            end_time=time(11, 0),
        )
    )
    _lesson(context, "Afternoon lesson", time(13, 0), time(14, 0))

    for suggestion in engine.suggestions(reference=MONDAY, now=time(7, 0)):
        if suggestion.start is None:
            continue
        assert not (suggestion.start < time(11, 0) and suggestion.start >= time(9, 0))


def test_an_examination_counts_as_the_last_commitment_of_the_day(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    _lesson(context, "Morning lesson", time(9, 0), time(10, 0))
    context.assessments.add(
        Assessment(
            title="Maths paper 1",
            kind="exam",
            due_on=MONDAY,
            start_time=time(15, 0),
            end_time=time(16, 30),
        )
    )

    after = next(
        item
        for item in engine.suggestions(reference=MONDAY, now=time(8, 0))
        if item.rule == "after_school"
    )

    assert after.start == time(16, 30)
    assert "finishes at 16:30" in after.reason


# ------------------------------------------------- weekends and study time


def test_a_free_weekend_day_gets_a_longer_suggestion(
    engine: RecommendationService, context: DataContext
) -> None:
    context.activities.add(
        Activity(
            title="Evening run",
            activity_type="run",
            occurred_on=SATURDAY - timedelta(days=2),
            duration_minutes=35,
        )
    )

    suggestion = next(
        item
        for item in engine.suggestions(reference=SATURDAY, now=time(9, 0))
        if item.rule == "free_weekend"
    )

    assert suggestion.minutes >= 40
    assert "It is Saturday" in suggestion.reason
    assert "nothing timetabled and nothing recorded yet" in suggestion.reason


def test_a_weekend_day_with_something_on_it_is_not_called_free(
    engine: RecommendationService, context: DataContext
) -> None:
    _lesson(context, "Saturday club", time(10, 0), time(12, 0), weekday=SATURDAY.weekday())
    _history(context)

    assert "free_weekend" not in _rules(engine.suggestions(reference=SATURDAY, now=time(9, 0)))


def test_a_long_study_day_is_answered_with_standing_up(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    context.focus.start(
        FocusSession(
            occurred_on=MONDAY,
            started_at=f"{MONDAY.isoformat()}T16:00:00",
            planned_minutes=STUDY_BREAK_MINUTES,
            focus_seconds=STUDY_BREAK_MINUTES * 60,
            subject="Physics",
            status="finished",
        )
    )

    suggestion = next(
        item
        for item in engine.suggestions(reference=MONDAY, now=time(19, 0))
        if item.rule == "study_break"
    )

    assert suggestion.minutes == 15
    assert "1 h 30 min of focus time today" in suggestion.reason


def test_a_short_study_day_is_left_alone(
    engine: RecommendationService, context: DataContext
) -> None:
    _history(context)
    context.focus.start(
        FocusSession(
            occurred_on=MONDAY,
            started_at=f"{MONDAY.isoformat()}T16:00:00",
            planned_minutes=25,
            focus_seconds=25 * 60,
            status="finished",
        )
    )

    assert "study_break" not in _rules(engine.suggestions(reference=MONDAY, now=time(19, 0)))


# ------------------------------------------------------------ in general


def test_every_suggestion_still_explains_itself_with_real_numbers(
    engine: RecommendationService, context: DataContext
) -> None:
    _school_day(context)
    _history(context)
    context.assessments.add(
        Assessment(title="Physics paper 2", kind="exam", due_on=MONDAY + timedelta(days=1))
    )
    context.focus.start(
        FocusSession(
            occurred_on=MONDAY,
            started_at=f"{MONDAY.isoformat()}T16:00:00",
            planned_minutes=120,
            focus_seconds=120 * 60,
            status="finished",
        )
    )

    suggestions = engine.suggestions(reference=MONDAY, now=time(7, 0), limit=5)

    assert suggestions
    for suggestion in suggestions:
        assert suggestion.reason.strip()
        assert suggestion.title.strip()


def test_no_suggestion_anywhere_tells_a_student_to_push_through(
    engine: RecommendationService, context: DataContext
) -> None:
    banned = ("push through", "no excuses", "make up for", "owe", "fall behind")
    _school_day(context)
    _history(context, days_ago=10)
    context.assessments.add(
        Assessment(title="Physics paper 2", kind="exam", due_on=MONDAY + timedelta(days=1))
    )
    for day, clock in ((MONDAY, time(7, 0)), (SATURDAY, time(9, 0))):
        for suggestion in engine.suggestions(reference=day, now=clock, limit=5):
            lowered = suggestion.reason.lower()
            assert not any(phrase in lowered for phrase in banned), suggestion.rule
