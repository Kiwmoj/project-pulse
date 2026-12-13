"""The Command Center snapshot."""

from __future__ import annotations

from datetime import date, time, timedelta

from pulse.data.context import DataContext
from pulse.data.models import (
    Achievement,
    Activity,
    Assessment,
    CheckIn,
    FocusSession,
    JournalEntry,
    UserProfile,
)
from pulse.services.dashboard_service import DashboardService


def test_empty_database_reports_a_first_run(context: DataContext, today: date) -> None:
    snapshot = DashboardService(context).snapshot(reference=today)

    assert snapshot.is_first_run
    assert snapshot.display_name == ""
    assert snapshot.overview.is_empty
    assert snapshot.week.is_empty
    assert snapshot.progress.is_empty
    assert snapshot.upcoming == ()
    assert snapshot.recent == ()
    assert snapshot.week.total_minutes == 0
    assert snapshot.week.best_day is None


def test_overview_counts_only_today(seeded: DataContext, today: date) -> None:
    overview = DashboardService(seeded).snapshot(reference=today, now=time(9, 0)).overview

    assert overview.activity_count == 2
    assert overview.active_minutes == 45
    assert overview.classes_total == 2
    assert overview.classes_remaining == 2
    assert not overview.journal_written


def test_classes_remaining_respects_the_clock(seeded: DataContext, today: date) -> None:
    service = DashboardService(seeded)
    assert service.snapshot(reference=today, now=time(13, 0)).overview.classes_remaining == 1
    assert service.snapshot(reference=today, now=time(20, 0)).overview.classes_remaining == 0


def test_journal_entry_is_detected(seeded: DataContext, today: date) -> None:
    seeded.journal.add(JournalEntry(entry_date=today, body="Good session."))
    assert DashboardService(seeded).snapshot(reference=today).overview.journal_written


def test_week_has_seven_ordered_bars(seeded: DataContext, today: date) -> None:
    week = DashboardService(seeded, week_start=0).snapshot(reference=today).week

    assert len(week.bars) == 7
    assert week.start.weekday() == 0
    assert [bar.label for bar in week.bars][:3] == ["Mon", "Tue", "Wed"]
    assert sum(bar.minutes for bar in week.bars) == week.total_minutes == 125
    assert week.active_days == 3
    assert week.average_minutes == 18
    assert week.peak_minutes == 60
    assert week.best_day is not None and week.best_day.minutes == 60
    assert [bar.is_today for bar in week.bars].count(True) == 1


def test_week_start_preference_changes_the_order(seeded: DataContext, today: date) -> None:
    sunday_first = DashboardService(seeded, week_start=6).snapshot(reference=today).week
    assert sunday_first.bars[0].label == "Sun"
    assert sunday_first.start.weekday() == 6


def test_week_start_setter_rejects_other_days(context: DataContext) -> None:
    service = DashboardService(context)
    service.week_start = 3
    assert service.week_start == 0


def test_upcoming_and_recent_are_limited(seeded: DataContext, today: date) -> None:
    snapshot = DashboardService(seeded).snapshot(reference=today, now=time(7, 0))
    assert [entry.title for entry in snapshot.upcoming] == ["Biology", "Mathematics"]
    assert len(snapshot.recent) == 4
    assert snapshot.recent[0].occurred_on == today


def test_progress_totals(seeded: DataContext, today: date) -> None:
    seeded.achievements.add(Achievement(code="first_steps", title="First Steps"))
    seeded.achievements.add(Achievement(code="week_one", title="Week One"))
    seeded.achievements.unlock("first_steps")

    progress = DashboardService(seeded).snapshot(reference=today).progress

    assert progress.total_activities == 4
    assert progress.total_minutes == 125
    assert progress.achievements_unlocked == 1
    assert progress.achievements_total == 2
    assert progress.achievement_ratio == 0.5
    assert not progress.is_empty


def test_streak_counts_consecutive_days(context: DataContext, today: date) -> None:
    for offset in range(4):
        context.activities.add(
            Activity(
                title="Daily walk",
                occurred_on=today - timedelta(days=offset),
                duration_minutes=15,
            )
        )
    assert DashboardService(context).snapshot(reference=today).progress.streak_days == 4


def test_streak_survives_a_day_that_has_not_been_logged_yet(
    context: DataContext, today: date
) -> None:
    for offset in (1, 2, 3):
        context.activities.add(
            Activity(
                title="Walk", occurred_on=today - timedelta(days=offset), duration_minutes=15
            )
        )
    assert DashboardService(context).snapshot(reference=today).progress.streak_days == 3


def test_streak_breaks_after_two_quiet_days(context: DataContext, today: date) -> None:
    context.activities.add(
        Activity(title="Walk", occurred_on=today - timedelta(days=2), duration_minutes=15)
    )
    assert DashboardService(context).snapshot(reference=today).progress.streak_days == 0


def test_display_name_comes_from_the_profile(context: DataContext, today: date) -> None:
    context.profiles.save(UserProfile(display_name="Alex"))
    assert DashboardService(context).snapshot(reference=today).display_name == "Alex"


# ------------------------------------------------- school and well-being


def test_the_school_section_is_quiet_until_there_is_something_to_say(
    context: DataContext, today: date
) -> None:
    school = DashboardService(context).snapshot(reference=today).school

    assert school.is_empty
    assert school.focus_label == "No focus time recorded today"
    assert school.exam_label == "Nothing written down"
    assert school.checkin_label == "Not answered yet today"


def test_focus_time_on_the_dashboard_comes_from_the_focus_table(
    context: DataContext, today: date
) -> None:
    for minutes in (25, 35):
        context.focus.start(
            FocusSession(
                occurred_on=today,
                started_at=f"{today.isoformat()}T16:00:00",
                planned_minutes=minutes,
                focus_seconds=minutes * 60,
                status="finished",
            )
        )
    context.focus.start(
        FocusSession(
            occurred_on=today - timedelta(days=1),
            started_at=f"{today.isoformat()}T16:00:00",
            planned_minutes=60,
            focus_seconds=3600,
            status="finished",
        )
    )

    school = DashboardService(context).snapshot(reference=today).school

    assert school.focus_minutes == 60
    assert school.focus_sessions == 2
    assert school.focus_label == "1 h across 2 sessions"


def test_the_dashboard_names_the_nearest_assessment_and_counts_the_rest(
    context: DataContext, today: date
) -> None:
    context.assessments.add(
        Assessment(title="Physics paper 2", kind="exam", due_on=today + timedelta(days=7))
    )
    context.assessments.add(
        Assessment(title="French speaking", kind="test", due_on=today + timedelta(days=1))
    )

    school = DashboardService(context).snapshot(reference=today).school

    assert school.next_assessment is not None
    assert school.next_assessment.title == "French speaking"
    assert school.countdown == "Tomorrow"
    assert school.exam_label == "French speaking - tomorrow"
    assert school.assessments_ahead == 2


def test_the_dashboard_repeats_the_check_in_without_scoring_it(
    context: DataContext, today: date
) -> None:
    context.checkins.save(
        CheckIn(entry_date=today, energy=2, sleep_quality=3, soreness=4)
    )

    school = DashboardService(context).snapshot(reference=today).school

    assert school.checked_in
    assert school.checkin_label == "energy low, sleep alright, soreness sore"
    assert school.lighter_day
    assert not hasattr(school, "readiness_score")


def test_a_cheerful_check_in_does_not_ask_for_a_lighter_day(
    context: DataContext, today: date
) -> None:
    context.checkins.save(CheckIn(entry_date=today, energy=5, sleep_quality=4, soreness=1))

    school = DashboardService(context).snapshot(reference=today).school

    assert school.checked_in
    assert not school.lighter_day
