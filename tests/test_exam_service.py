"""Exam week: the countdown, the revision behind it and the heavy days.

The service reads the timetable and never writes to it, so several of these
tests are about what it leaves alone.
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import Assessment, FocusSession, SchoolScheduleEntry
from pulse.services.exam_service import (
    BUSY_MINUTES,
    EASY_DAY_MINUTES,
    REVISION_WINDOW_DAYS,
    WORKLOAD_DAYS,
    ExamService,
    kind_label,
)

TODAY = date(2026, 3, 11)  # a Wednesday


@pytest.fixture
def exams(context: DataContext) -> ExamService:
    return ExamService(context)


def _due(
    exams: ExamService,
    *,
    title: str = "Physics paper 2",
    subject: str | None = "Physics",
    kind: str = "exam",
    days: int = 7,
    start: time | None = None,
    end: time | None = None,
    target: int = 0,
) -> Assessment:
    return exams.add(
        Assessment(
            title=title,
            subject=subject,
            kind=kind,
            due_on=TODAY + timedelta(days=days),
            start_time=start,
            end_time=end,
            revision_target_minutes=target,
        )
    )


def _lesson(
    context: DataContext,
    *,
    title: str = "Double maths",
    weekday: int = TODAY.weekday(),
    start: time = time(9, 0),
    end: time = time(10, 30),
    category: str = "lesson",
) -> SchoolScheduleEntry:
    return context.schedule.add(
        SchoolScheduleEntry(
            title=title,
            day_of_week=weekday,
            start_time=start,
            end_time=end,
            category=category,
        )
    )


def _studied(context: DataContext, *, subject: str, minutes: int, day: date) -> None:
    context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=minutes,
            focus_seconds=minutes * 60,
            subject=subject,
            status="finished",
        )
    )


# ------------------------------------------------------------ the countdown


def test_the_countdown_is_said_in_words(exams: ExamService) -> None:
    for days, expected in ((0, "Today"), (1, "Tomorrow"), (3, "In 3 days"), (7, "In 1 week")):
        card = exams.card(
            _due(exams, title=f"Paper {days}", days=days).id or 0, today=TODAY
        )
        assert card is not None
        assert card.countdown == expected


def test_what_is_coming_is_listed_nearest_first(exams: ExamService) -> None:
    _due(exams, title="Later paper", days=20)
    _due(exams, title="Sooner test", kind="test", days=2)

    upcoming = exams.upcoming(today=TODAY)

    assert [card.title for card in upcoming] == ["Sooner test", "Later paper"]
    assert upcoming[0].kind_label == "Test"


def test_something_marked_done_leaves_the_countdown(exams: ExamService) -> None:
    """It stays on record, under what is behind you."""
    assessment = _due(exams, days=2)

    exams.set_done(assessment.id or 0)

    assert exams.upcoming(today=TODAY) == ()
    assert [card.title for card in exams.past(today=TODAY)] == [assessment.title]
    assert exams.past(today=TODAY)[0].countdown == "Done"


def test_a_day_that_has_passed_is_not_still_coming_up(exams: ExamService) -> None:
    _due(exams, title="Last week's test", kind="test", days=-6)

    assert exams.upcoming(today=TODAY) == ()
    assert exams.past(today=TODAY)[0].countdown == "6 days ago"


# -------------------------------------------------------------- the revision


def test_revision_is_counted_from_the_sessions_you_named(
    exams: ExamService, context: DataContext
) -> None:
    assessment = _due(exams, subject="Physics", target=300)
    _studied(context, subject="Physics", minutes=50, day=TODAY - timedelta(days=1))
    _studied(context, subject="Physics", minutes=40, day=TODAY)
    _studied(context, subject="Maths", minutes=60, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.recorded_minutes == 90
    assert card.remaining_minutes == 210
    assert card.fraction == pytest.approx(0.3)
    assert "1 h 30 min of 5 h planned" in card.revision_display


def test_a_session_with_no_subject_counts_towards_nothing(
    exams: ExamService, context: DataContext
) -> None:
    """Pulse cannot know what it was for, so it does not guess."""
    assessment = _due(exams, subject="Physics", target=120)
    _studied(context, subject="", minutes=90, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.recorded_minutes == 0


def test_an_assessment_with_no_subject_says_why_it_counts_nothing(
    exams: ExamService, context: DataContext
) -> None:
    assessment = _due(exams, subject=None, target=120)
    _studied(context, subject="Physics", minutes=90, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.recorded_minutes == 0
    assert "No subject set" in card.revision_display


def test_revision_older_than_the_window_is_not_counted(
    exams: ExamService, context: DataContext
) -> None:
    """An exam entered today is not credited with a whole term of study."""
    assessment = _due(exams, subject="Physics", target=300)
    _studied(
        context,
        subject="Physics",
        minutes=120,
        day=TODAY - timedelta(days=REVISION_WINDOW_DAYS + 3),
    )
    _studied(context, subject="Physics", minutes=30, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.recorded_minutes == 30
    assert "counted since" in card.revision_display


def test_with_no_target_the_time_is_still_reported(
    exams: ExamService, context: DataContext
) -> None:
    assessment = _due(exams, subject="French", target=0)
    _studied(context, subject="French", minutes=45, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert not card.has_target
    assert card.fraction == 0.0
    assert "45 min of French" in card.revision_display
    assert card.per_day_note is None


def test_the_daily_note_divides_the_students_own_target(exams: ExamService) -> None:
    assessment = _due(exams, days=5, target=300)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.per_day_note is not None
    assert "1 h a day" in card.per_day_note
    assert "It is your target" in card.per_day_note


def test_a_target_already_met_asks_for_nothing_more(
    exams: ExamService, context: DataContext
) -> None:
    assessment = _due(exams, subject="Physics", days=5, target=60)
    _studied(context, subject="Physics", minutes=90, day=TODAY)

    card = exams.card(assessment.id or 0, today=TODAY)

    assert card is not None
    assert card.remaining_minutes == 0
    assert card.fraction == 1.0
    assert card.per_day_note is None


# ------------------------------------------------------------- the workload


def test_a_day_is_heavy_because_of_what_is_written_down(
    exams: ExamService, context: DataContext
) -> None:
    for hour in (9, 11, 13, 15):
        _lesson(
            context,
            title=f"Lesson at {hour}",
            start=time(hour, 0),
            end=time(hour + 1, 30),
        )

    day = exams.day(TODAY)

    assert day.timetable_minutes == 360
    assert day.total_minutes >= BUSY_MINUTES
    assert day.is_busy
    assert "6 h timetabled across 4 entries" in day.reason


def test_an_exam_makes_a_day_heavy_whatever_the_clock_says(
    exams: ExamService, context: DataContext
) -> None:
    _due(exams, days=0, start=time(9, 0), end=time(10, 45))

    day = exams.day(TODAY)

    assert day.timetable_minutes == 0
    assert day.is_busy
    assert day.sittings
    assert "exam: Physics paper 2" in day.reason


def test_a_quiet_day_is_left_alone(exams: ExamService, context: DataContext) -> None:
    _lesson(context, start=time(9, 0), end=time(10, 0))

    day = exams.day(TODAY)

    assert not day.is_busy
    assert day.suggestion is None


def test_the_suggestion_for_a_heavy_day_is_optional_in_its_wording(
    exams: ExamService,
) -> None:
    _due(exams, days=0, start=time(9, 0), end=time(10, 45))

    suggestion = exams.day(TODAY).suggestion

    assert suggestion is not None
    assert f"{EASY_DAY_MINUTES} minutes" in suggestion
    assert "resting instead is a perfectly good answer" in suggestion


def test_the_workload_covers_a_fortnight_including_the_empty_days(
    exams: ExamService,
) -> None:
    workload = exams.workload(today=TODAY)

    assert len(workload) == WORKLOAD_DAYS
    assert workload[0].day == TODAY
    assert all(not day.is_busy for day in workload)
    assert workload[0].reason == "Nothing written down for this day"


def test_reading_the_workload_changes_nothing_in_the_timetable(
    exams: ExamService, context: DataContext
) -> None:
    """Pulse never reorganises a week it was asked to describe."""
    _lesson(context, title="Double maths")
    before = [entry.model_dump() for entry in context.schedule.list_all()]

    exams.overview(today=TODAY)

    assert [entry.model_dump() for entry in context.schedule.list_all()] == before


def test_the_overview_says_what_is_next(exams: ExamService) -> None:
    _due(exams, title="French speaking", kind="test", days=1)
    _due(exams, days=9)

    overview = exams.overview(today=TODAY)

    assert overview.summary == "2 assessments ahead - next is French speaking tomorrow"
    assert overview.next_up is not None and overview.next_up.title == "French speaking"


def test_an_empty_overview_says_so(exams: ExamService) -> None:
    overview = exams.overview(today=TODAY)

    assert overview.is_empty
    assert overview.summary == "Nothing coming up"
    assert overview.busy_days == ()


def test_the_kinds_are_named_in_words() -> None:
    assert kind_label("exam") == "Exam"
    assert kind_label("coursework") == "Coursework"


def test_subjects_are_offered_back_from_everywhere_they_appear(
    exams: ExamService, context: DataContext
) -> None:
    _due(exams, subject="Physics")
    _studied(context, subject="French", minutes=30, day=TODAY)
    context.schedule.add(
        SchoolScheduleEntry(
            title="History",
            subject="History",
            day_of_week=1,
            start_time=time(9, 0),
            end_time=time(10, 0),
        )
    )

    assert exams.subjects() == ["French", "History", "Physics"]
