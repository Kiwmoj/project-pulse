"""Analytics: counted, never estimated.

Most of these tests are about the gaps. A week with nothing in it has to
stay a week with nothing in it - not be skipped, not be filled in, and not
be averaged away - because that is the difference between a chart of what
happened and a chart that looks tidy.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import (
    Activity,

    ExerciseSet,
    FocusSession,
    JournalEntry,
    LevelMilestone,
)
from pulse.services.analytics_service import (
    DEFAULT_MONTHS,
    DEFAULT_WEEKS,
    DEFAULT_WINDOW_DAYS,
    MONTHS,
    WEEKS,
    AnalyticsService,
)

#: A Wednesday, so the week it belongs to is unambiguous.
TODAY = date(2026, 3, 11)
MONDAY = date(2026, 3, 9)


@pytest.fixture
def analytics(context: DataContext) -> AnalyticsService:
    return AnalyticsService(context)


def _activity(
    context: DataContext,
    *,
    day: date = TODAY,
    minutes: int = 30,
    kind: str = "run",
    distance: float | None = None,
    title: str = "Session",
) -> Activity:
    return context.activities.add(
        Activity(
            title=title,
            activity_type=kind,
            occurred_on=day,
            duration_minutes=minutes,
            distance_km=distance,
        )
    )


def _focus(context: DataContext, *, day: date = TODAY, minutes: int = 25) -> None:
    context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=minutes,
            focus_seconds=minutes * 60,
            status="finished",
        )
    )


# ----------------------------------------------------------------- periods


def test_the_week_trend_covers_every_week_including_the_empty_ones(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, day=TODAY, minutes=40)
    _activity(context, day=TODAY - timedelta(weeks=3), minutes=25)

    series = analytics.movement(grain=WEEKS, today=TODAY)

    assert len(series.points) == DEFAULT_WEEKS
    assert series.points[-1].minutes == 40
    assert series.points[-4].minutes == 25
    assert [point.minutes for point in series.points[-3:-1]] == [0, 0]
    assert series.active_periods == 2


def test_an_empty_week_is_a_point_rather_than_a_gap(
    analytics: AnalyticsService, context: DataContext
) -> None:
    """Skipping it would make a quiet fortnight look like a busy one."""
    _activity(context, day=TODAY)

    series = analytics.movement(grain=WEEKS, today=TODAY)
    empty = [point for point in series.points if point.is_empty]

    assert len(empty) == DEFAULT_WEEKS - 1
    assert all(point.label for point in empty)
    assert empty[0].tooltip.endswith("nothing recorded")


def test_the_month_trend_runs_to_the_month_ends(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, day=date(2026, 1, 31), minutes=30)
    _activity(context, day=date(2026, 2, 1), minutes=45)

    series = analytics.movement(grain=MONTHS, today=TODAY)
    labels = [point.label for point in series.points]

    assert len(series.points) == DEFAULT_MONTHS
    assert labels[-1] == "Mar"
    assert series.points[-3].minutes == 30
    assert series.points[-2].minutes == 45


def test_a_week_counts_the_days_it_actually_holds(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, day=MONDAY, minutes=20)
    _activity(context, day=MONDAY + timedelta(days=6), minutes=20)
    _activity(context, day=MONDAY - timedelta(days=1), minutes=99)

    series = analytics.movement(grain=WEEKS, today=TODAY)

    assert series.points[-1].minutes == 40
    assert series.points[-2].minutes == 99


# ------------------------------------------------------------ distribution


def test_the_distribution_is_of_recorded_minutes_only(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="run", minutes=60)
    _activity(context, kind="walk", minutes=30)
    _activity(context, kind="walk", minutes=10)

    shares = analytics.distribution(today=TODAY)

    assert [share.key for share in shares] == ["run", "walk"]
    assert shares[0].percent_label == "60%"
    assert shares[1].sessions == 2
    assert round(sum(share.fraction for share in shares), 6) == 1.0


def test_a_type_with_nothing_recorded_does_not_appear(
    analytics: AnalyticsService, context: DataContext
) -> None:
    """A zero-height slice would be a type the student never did."""
    _activity(context, kind="run")

    assert [share.key for share in analytics.distribution(today=TODAY)] == ["run"]


def test_the_distribution_window_has_an_edge(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, day=TODAY - timedelta(days=DEFAULT_WINDOW_DAYS + 5), kind="cycle")
    _activity(context, day=TODAY, kind="run")

    assert [share.key for share in analytics.distribution(today=TODAY)] == ["run"]


def test_distance_is_carried_where_the_type_has_one(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="run", distance=8.2, minutes=45)
    _activity(context, kind="strength", minutes=45)

    shares = {share.key: share for share in analytics.distribution(today=TODAY)}

    assert shares["run"].distance_km == 8.2
    assert "8.2 km" in shares["run"].detail
    assert shares["strength"].distance_km == 0
    assert "km" not in shares["strength"].detail


# -------------------------------------------------------------- frequency


def test_frequency_counts_sessions_per_weekday(
    analytics: AnalyticsService, context: DataContext
) -> None:
    for offset in (0, 7, 14):
        _activity(context, day=MONDAY - timedelta(days=offset), minutes=30)
    _activity(context, day=MONDAY + timedelta(days=3), minutes=20)

    frequency = analytics.frequency(today=TODAY)

    monday = frequency.days[0]
    assert monday.sessions == 3
    assert monday.minutes == 90
    assert frequency.busiest is not None and frequency.busiest.label == "Mon"
    assert "most often a Mon" in frequency.summary


def test_frequency_says_how_often_rather_than_whether_it_is_enough(
    analytics: AnalyticsService, context: DataContext
) -> None:
    for offset in range(4):
        _activity(context, day=TODAY - timedelta(days=offset * 7))

    summary = analytics.frequency(today=TODAY).summary

    assert "about" in summary
    assert "target" not in summary.lower()
    assert "should" not in summary.lower()


def test_an_empty_window_says_nothing_was_recorded(
    analytics: AnalyticsService,
) -> None:
    frequency = analytics.frequency(today=TODAY)

    assert frequency.is_empty
    assert frequency.summary == "Nothing recorded in this window"
    assert frequency.busiest is None


# ------------------------------------------------------ the other histories


def test_study_history_reads_the_focus_sessions(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _focus(context, day=TODAY, minutes=50)
    _focus(context, day=TODAY, minutes=25)
    _focus(context, day=TODAY - timedelta(weeks=2), minutes=30)

    series = analytics.study_history(grain=WEEKS, today=TODAY)

    assert series.points[-1].minutes == 75
    assert series.points[-1].sessions == 2
    assert series.points[-3].minutes == 30


def test_a_focus_session_with_no_time_on_it_is_not_a_session(
    analytics: AnalyticsService, context: DataContext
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

    assert analytics.study_history(grain=WEEKS, today=TODAY).is_empty


def test_training_history_counts_strength_sessions_only(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="strength", minutes=45)
    _activity(context, kind="run", minutes=45)

    series = analytics.training_history(grain=WEEKS, today=TODAY)

    assert series.points[-1].sessions == 1
    assert series.points[-1].minutes == 45


def test_the_distance_history_covers_the_types_that_have_one(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="walk", distance=3.0, minutes=35)
    _activity(context, kind="cycle", distance=12.0, minutes=40)
    _activity(context, kind="strength", minutes=40)

    series = analytics.distance_history(grain=WEEKS, today=TODAY)

    assert series.points[-1].sessions == 2
    assert series.points[-1].distance_km == 15.0


# ------------------------------------------------------------ progressions


def test_the_movements_charted_are_the_ones_with_the_most_sets(
    analytics: AnalyticsService, context: DataContext
) -> None:
    activity = _activity(context, kind="strength", minutes=45)
    squat = context.exercises.ensure("Goblet squat")
    press = context.exercises.ensure("Press-up")
    context.exercise_sets.replace_for_activity(
        activity.id or 0,
        [
            ExerciseSet(
                exercise_id=squat.id,
                exercise_name=squat.name,
                position=index,
                reps=8,
                weight_kg=20.0,
            )
            for index in range(3)
        ]
        + [
            ExerciseSet(
                exercise_id=press.id,
                exercise_name=press.name,
                position=3,
                reps=12,
            )
        ],
    )

    progressions = analytics.progressions(limit=2)

    assert [item.exercise.name for item in progressions] == ["Goblet squat", "Press-up"]
    assert progressions[0].points[0].heaviest_kg == 20.0


def test_nothing_logged_means_nothing_charted(analytics: AnalyticsService) -> None:
    assert analytics.progressions() == ()


# -------------------------------------------------------------- milestones


def test_milestones_come_from_three_places_and_each_says_which(
    analytics: AnalyticsService, context: DataContext
) -> None:
    context.journal.add(
        JournalEntry(
            entry_date=TODAY - timedelta(days=1),
            title="First 10k",
            body="Did not stop once.",
            is_milestone=True,
        )
    )
    context.levels.record(
        LevelMilestone(level=3, reached_on=TODAY - timedelta(days=2), total_xp=180)
    )

    milestones = analytics.milestones()

    assert [item.kind for item in milestones] == ["journal", "level"]
    assert milestones[0].title == "First 10k"
    assert milestones[0].detail == "Marked in your journal"
    assert "180 XP" in milestones[1].detail


def test_an_unmarked_journal_entry_is_not_a_milestone(
    analytics: AnalyticsService, context: DataContext
) -> None:
    context.journal.add(
        JournalEntry(entry_date=TODAY, body="An ordinary Tuesday.")
    )

    assert analytics.milestones() == ()


def test_milestones_are_newest_first(
    analytics: AnalyticsService, context: DataContext
) -> None:
    for offset in (10, 1, 5):
        context.journal.add(
            JournalEntry(
                entry_date=TODAY - timedelta(days=offset),
                title=f"Day {offset}",
                body="Something.",
                is_milestone=True,
            )
        )

    days = [item.day for item in analytics.milestones()]

    assert days == sorted(days, reverse=True)


# ---------------------------------------------------------------- overview


def test_an_empty_database_charts_nothing(analytics: AnalyticsService) -> None:
    overview = analytics.overview(today=TODAY)

    assert overview.is_empty
    assert not overview.has_movement
    assert not overview.has_study
    assert overview.distribution == ()
    assert overview.milestones == ()


def test_the_overview_reads_every_section_at_the_chosen_grain(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="run", minutes=40, distance=6.0)
    _focus(context, minutes=25)

    overview = analytics.overview(grain=MONTHS, today=TODAY)

    assert overview.grain == MONTHS
    assert len(overview.movement.points) == DEFAULT_MONTHS
    assert len(overview.study.points) == DEFAULT_MONTHS
    assert overview.has_movement and overview.has_study
    assert not overview.is_empty


def test_nothing_in_the_overview_ranks_the_student_against_anybody(
    analytics: AnalyticsService, context: DataContext
) -> None:
    _activity(context, kind="run", minutes=40)

    overview = analytics.overview(today=TODAY)

    for forbidden in ("percentile", "rank", "average_user", "compared_to", "score"):
        assert not hasattr(overview, forbidden)
        assert not hasattr(overview.frequency, forbidden)
