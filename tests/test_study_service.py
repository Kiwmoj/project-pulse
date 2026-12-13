"""Study Mode: what the clock recorded, and what it refused to invent.

The service never guesses at time. Every test here is about the difference
between what was planned and what actually ran.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from pathlib import Path

import pytest

from pulse.data.context import DataContext
from pulse.data.database import Database
from pulse.data.migrations import migrate
from pulse.data.models import SchoolScheduleEntry
from pulse.services.study_service import (
    BREAK_AFTER_MINUTES,
    FINISHED,
    HISTORY_DAYS,
    INTERRUPTED,
    MAX_FOCUS_MINUTES,
    MIN_FOCUS_MINUTES,
    RUNNING,
    STOPPED,
    StudyService,
    describe_status,
)
from pulse.services.xp_service import XPService

TODAY = date(2026, 3, 11)  # a Wednesday


@pytest.fixture
def study(context: DataContext) -> StudyService:
    return StudyService(context)


def _ran(
    study: StudyService,
    *,
    minutes: int,
    planned: int | None = None,
    subject: str | None = None,
    day: date = TODAY,
    hour: int = 16,
    status: str = FINISHED,
    notes: str | None = None,
):
    """A session that started, ran for a while and closed."""
    session = study.start(
        planned_minutes=planned or minutes,
        subject=subject,
        day=day,
        now=f"{day.isoformat()}T{hour:02d}:00:00",
    )
    close = study.finish if status == FINISHED else study.stop
    return close(
        session.id or 0,
        focus_seconds=minutes * 60,
        notes=notes,
        now=f"{day.isoformat()}T{hour:02d}:{minutes % 60:02d}:00",
    )


# -------------------------------------------------------------- the record


def test_a_session_is_on_record_from_the_moment_it_starts(
    study: StudyService, context: DataContext
) -> None:
    """Not when it ends - a session that never ends would never exist."""
    started = study.start(planned_minutes=25, subject="Physics", day=TODAY)

    assert context.focus.count() == 1
    stored = context.focus.get(started.id or 0)
    assert stored is not None
    assert stored.status == RUNNING
    assert stored.focus_seconds == 0
    assert stored.ended_at is None


def test_the_clock_is_written_down_while_it_runs(
    study: StudyService, context: DataContext
) -> None:
    session = study.start(planned_minutes=25, day=TODAY)

    study.record(session.id or 0, focus_seconds=615, break_seconds=0)

    stored = context.focus.get(session.id or 0)
    assert stored is not None
    assert stored.focus_seconds == 615
    assert stored.focus_minutes == 10


def test_finishing_records_the_seconds_it_ran_not_the_plan(
    study: StudyService,
) -> None:
    session = study.start(planned_minutes=25, day=TODAY)

    closed = study.finish(session.id or 0, focus_seconds=1480)

    assert closed is not None
    assert closed.focus_seconds == 1480
    assert closed.focus_minutes == 24  # rounded down, never up
    assert closed.status == FINISHED
    assert closed.ended_at


def test_stopping_early_keeps_only_what_it_ran(study: StudyService) -> None:
    session = study.start(planned_minutes=50, day=TODAY)

    closed = study.stop(session.id or 0, focus_seconds=300)

    assert closed is not None
    assert closed.status == STOPPED
    assert closed.focus_minutes == 5
    assert closed.planned_minutes == 50
    assert not closed.reached_the_plan


def test_break_time_is_kept_apart_from_focus(study: StudyService) -> None:
    """Neither can inflate the other."""
    session = study.start(planned_minutes=25, day=TODAY)

    closed = study.finish(session.id or 0, focus_seconds=1500, break_seconds=300)

    assert closed is not None
    assert closed.focus_minutes == 25
    assert closed.break_minutes == 5
    assert study.day(TODAY).minutes == 25


def test_a_length_outside_what_the_timer_allows_is_brought_back_in(
    study: StudyService,
) -> None:
    assert study.start(planned_minutes=9999, day=TODAY).planned_minutes == MAX_FOCUS_MINUTES
    assert study.start(planned_minutes=1, day=TODAY).planned_minutes == MIN_FOCUS_MINUTES


# ---------------------------------------------------------- what was lost


def test_a_session_pulse_never_saw_end_keeps_its_seconds(
    study: StudyService, context: DataContext
) -> None:
    """The application was quit. The time that ran still happened."""
    session = study.start(planned_minutes=50, day=TODAY)
    study.record(session.id or 0, focus_seconds=1320)

    closed = study.reconcile()

    assert len(closed) == 1
    assert closed[0].status == INTERRUPTED
    assert closed[0].focus_minutes == 22
    assert context.focus.list_running() == []


def test_nothing_is_invented_to_fill_the_gap(study: StudyService) -> None:
    """Pulse cannot know whether the student kept working after it closed."""
    session = study.start(planned_minutes=50, day=TODAY)
    study.record(session.id or 0, focus_seconds=600)

    closed = study.reconcile()[0]

    assert closed.focus_seconds == 600
    assert closed.focus_seconds < closed.planned_minutes * 60


def test_reconciling_twice_closes_nothing_the_second_time(
    study: StudyService,
) -> None:
    study.start(planned_minutes=25, day=TODAY)

    assert len(study.reconcile()) == 1
    assert study.reconcile() == ()


def test_starting_a_session_closes_one_left_running(
    study: StudyService, context: DataContext
) -> None:
    first = study.start(planned_minutes=25, day=TODAY)
    study.record(first.id or 0, focus_seconds=300)

    study.start(planned_minutes=25, day=TODAY)

    stale = context.focus.get(first.id or 0)
    assert stale is not None and stale.status == INTERRUPTED
    assert len(context.focus.list_running()) == 1


def test_a_session_still_running_is_not_in_the_day_total(
    study: StudyService,
) -> None:
    """It is counted when it closes, not while it is still open."""
    _ran(study, minutes=20)
    running = study.start(planned_minutes=25, day=TODAY)
    study.record(running.id or 0, focus_seconds=600)

    summary = study.day(TODAY)

    assert summary.sessions == 1
    assert summary.minutes == 20
    assert study.running() is not None


# ------------------------------------------------------------- the reading


def test_the_daily_summary_adds_the_day_up(study: StudyService) -> None:
    _ran(study, minutes=25, subject="Physics", hour=16)
    _ran(study, minutes=40, subject="Maths", hour=18)
    _ran(study, minutes=15, subject="Physics", hour=20)

    summary = study.day(TODAY)

    assert summary.sessions == 3
    assert summary.minutes == 80
    assert summary.longest_seconds == 40 * 60
    assert summary.summary == "1 h 20 min across 3 sessions"
    assert [(total.subject, total.minutes) for total in summary.subjects] == [
        ("Maths", 40),
        ("Physics", 40),
    ]


def test_a_day_with_nothing_says_so_rather_than_showing_a_zero(
    study: StudyService,
) -> None:
    summary = study.day(TODAY)

    assert summary.is_empty
    assert summary.summary == "No study recorded today"
    assert summary.total_label == "Nothing yet"


def test_the_history_says_what_happened_including_what_did_not(
    study: StudyService,
) -> None:
    _ran(study, minutes=12, planned=50, subject="History", status=STOPPED)

    entry = study.history()[0]

    assert entry.title == "History"
    assert "12 min of 50 min planned" in entry.meta
    assert "stopped early" in entry.meta
    assert entry.status_label == "Stopped early"


def test_the_fortnight_includes_the_days_with_nothing_on_them(
    study: StudyService,
) -> None:
    _ran(study, minutes=30, day=TODAY - timedelta(days=3))

    daily = study.daily_minutes(today=TODAY)

    assert len(daily) == HISTORY_DAYS
    assert daily[-1] == (TODAY, 0)
    assert dict(daily)[TODAY - timedelta(days=3)] == 30


def test_only_the_sessions_you_named_appear_under_a_subject(
    study: StudyService,
) -> None:
    _ran(study, minutes=30, subject="French")
    _ran(study, minutes=25, subject=None)

    subjects = study.subjects(today=TODAY)

    assert [(total.subject, total.minutes) for total in subjects] == [("French", 30)]
    assert study.day(TODAY).minutes == 55


def test_the_status_is_said_in_words_a_student_would_use() -> None:
    assert describe_status(INTERRUPTED) == "Pulse closed while it ran"
    assert describe_status(STOPPED) == "Stopped early"


# ------------------------------------------------------------- the one nudge


def test_no_break_is_suggested_before_the_day_has_earned_one(
    study: StudyService,
) -> None:
    _ran(study, minutes=BREAK_AFTER_MINUTES - 10)

    assert study.break_prompt(day=TODAY, clock=time(17, 0)) is None


def test_a_walk_is_suggested_once_enough_has_been_studied(
    study: StudyService,
) -> None:
    _ran(study, minutes=BREAK_AFTER_MINUTES + 5)

    prompt = study.break_prompt(day=TODAY, clock=time(17, 0))

    assert prompt is not None
    assert prompt.blocked_by is None
    assert "suggestion, not a target" in prompt.reason


def test_the_suggestion_never_talks_over_what_is_timetabled(
    study: StudyService, context: DataContext
) -> None:
    """An examination comes first, and the prompt says so."""
    _ran(study, minutes=BREAK_AFTER_MINUTES + 20)
    context.schedule.add(
        SchoolScheduleEntry(
            title="Physics paper 2",
            category="exam",
            day_of_week=TODAY.weekday(),
            start_time=time(15, 30),
            end_time=time(17, 0),
        )
    )

    prompt = study.break_prompt(day=TODAY, clock=time(16, 0))

    assert prompt is not None
    assert prompt.blocked_by == "Physics paper 2 until 17:00"


def test_a_lesson_blocks_the_suggestion_just_as_an_exam_does(
    study: StudyService, context: DataContext
) -> None:
    _ran(study, minutes=BREAK_AFTER_MINUTES + 20)
    context.schedule.add(
        SchoolScheduleEntry(
            title="Double maths",
            category="lesson",
            day_of_week=TODAY.weekday(),
            start_time=time(9, 0),
            end_time=time(10, 30),
        )
    )

    assert study.break_prompt(day=TODAY, clock=time(9, 30)).blocked_by is not None
    assert study.break_prompt(day=TODAY, clock=time(11, 0)).blocked_by is None


# --------------------------------------------------------------- no scoring


def test_studying_earns_no_experience(
    study: StudyService, context: DataContext
) -> None:
    """A system that paid for hours at a desk would pay most for sleeping least."""
    for hour in range(8, 20):
        _ran(study, minutes=50, hour=hour)

    XPService(context).sync()

    assert context.xp.total() == 0


# -------------------------------------------------------------- persistence


def test_study_survives_closing_the_application(data_dir: Path) -> None:
    path = data_dir / "pulse.db"
    first = Database(path)
    first.connect()
    migrate(first)
    context = DataContext(first)
    service = StudyService(context)
    _ran(service, minutes=25, subject="Physics", notes="Past paper")
    running = service.start(planned_minutes=50, day=TODAY)
    service.record(running.id or 0, focus_seconds=900)
    first.close()

    second = Database(path)
    second.connect()
    reopened = DataContext(second)
    try:
        after = StudyService(reopened)
        closed = after.reconcile()
        assert [session.status for session in closed] == [INTERRUPTED]
        assert closed[0].focus_minutes == 15
        assert after.day(TODAY).minutes == 40
        assert after.history()[-1].session.notes == "Past paper"
    finally:
        second.close()
