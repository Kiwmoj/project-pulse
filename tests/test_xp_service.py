"""The experience engine: the rules, the ledger and the levels they add up to.

The engine is a function of the records, so these tests work the way the
application does - write a session, reconcile, read the ledger back - rather
than by calling award methods directly.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from pulse.data.context import DataContext
from pulse.data.database import Database
from pulse.data.migrations import migrate
from pulse.data.models import Activity, Workout
from pulse.services.xp_service import (
    CONSISTENT_WEEK,
    CONSISTENT_WEEK_POINTS,
    DAILY_SESSION_CAP,
    MAX_LENGTH_POINTS,
    NEW_ACTIVITY_TYPE,
    NEW_TYPE_POINTS,
    PLANNED_SESSION,
    PLANNED_POINTS,
    SESSION_LENGTH,
    SESSION_POINTS,
    SESSION_RECORDED,
    XP_RULES,
    XPService,
    level_for_xp,
    level_title,
    xp_for_level,
)

TODAY = date(2026, 3, 11)  # a Wednesday


def _record(
    context: DataContext,
    *,
    title: str = "Morning run",
    kind: str = "run",
    minutes: int = 30,
    day: date = TODAY,
    workout_id: int | None = None,
) -> Activity:
    return context.activities.add(
        Activity(
            title=title,
            activity_type=kind,
            occurred_on=day,
            duration_minutes=minutes,
            workout_id=workout_id,
        )
    )


def _points(context: DataContext, activity: Activity) -> dict[str, int]:
    return {
        event.rule: event.points
        for event in context.xp.list_for_source(f"activity:{activity.id}")
    }


@pytest.fixture
def xp(context: DataContext) -> XPService:
    return XPService(context)


# ------------------------------------------------------------- nothing yet


def test_an_empty_database_is_level_one_with_nothing_earned(
    xp: XPService, context: DataContext
) -> None:
    result = xp.sync()

    assert not result.changed
    assert context.xp.total() == 0
    standing = xp.standing()
    assert standing.level == 1
    assert standing.total_xp == 0
    assert not standing.has_started
    assert xp.overview(today=TODAY).is_empty


# ----------------------------------------------------------- what a session earns


def test_recording_a_session_earns_the_base_award_and_its_length(
    xp: XPService, context: DataContext
) -> None:
    activity = _record(context, minutes=30)

    xp.sync()

    assert _points(context, activity) == {
        SESSION_RECORDED: SESSION_POINTS,
        SESSION_LENGTH: 30 // 5,
        NEW_ACTIVITY_TYPE: NEW_TYPE_POINTS,
    }


def test_time_moving_stops_counting_after_an_hour(
    xp: XPService, context: DataContext
) -> None:
    """A three-hour session is worth no more than a one-hour one.

    On separate days, so the daily cap is not what makes them equal.
    """
    hour = _record(context, title="Hour", kind="run", minutes=60)
    three = _record(
        context,
        title="Three hours",
        kind="walk",
        minutes=180,
        day=TODAY - timedelta(days=1),
    )

    xp.sync()

    assert _points(context, hour)[SESSION_LENGTH] == MAX_LENGTH_POINTS
    assert _points(context, three)[SESSION_LENGTH] == MAX_LENGTH_POINTS


def test_a_session_started_from_a_plan_earns_the_plan_award(
    xp: XPService, context: DataContext
) -> None:
    plan = context.workouts.add(Workout(name="Full body base", focus="strength"))
    activity = _record(context, kind="strength", workout_id=plan.id)

    xp.sync()

    assert _points(context, activity)[PLANNED_SESSION] == PLANNED_POINTS


def test_only_the_first_session_of_a_kind_earns_the_new_kind_award(
    xp: XPService, context: DataContext
) -> None:
    first = _record(context, title="First ride", kind="cycle", day=TODAY - timedelta(days=2))
    second = _record(context, title="Second ride", kind="cycle")

    xp.sync()

    assert NEW_ACTIVITY_TYPE in _points(context, first)
    assert NEW_ACTIVITY_TYPE not in _points(context, second)


# ------------------------------------------------------------------ the cap


def test_a_days_sessions_are_capped(xp: XPService, context: DataContext) -> None:
    """Six sessions in one day are worth no more than the cap allows."""
    for index in range(6):
        _record(context, title=f"Session {index}", kind="run", minutes=45)

    xp.sync()

    session_points = sum(
        event.points
        for event in context.xp.list_all()
        if event.rule in {SESSION_RECORDED, SESSION_LENGTH, PLANNED_SESSION}
    )
    assert session_points == DAILY_SESSION_CAP


def test_trying_something_new_is_not_swallowed_by_the_cap(
    xp: XPService, context: DataContext
) -> None:
    """The cap is there to stop volume paying; exploring is not volume."""
    for index in range(4):
        _record(context, title=f"Run {index}", kind="run", minutes=45)
    explored = _record(context, title="First swim", kind="sport", minutes=30)

    xp.sync()

    assert _points(context, explored)[NEW_ACTIVITY_TYPE] == NEW_TYPE_POINTS


def test_a_capped_day_still_records_the_session_in_full(
    xp: XPService, context: DataContext
) -> None:
    for index in range(8):
        _record(context, title=f"Session {index}", kind="run", minutes=45)

    xp.sync()

    assert context.activities.count() == 8


# ------------------------------------------------------------ the weekly award


def test_three_active_days_in_a_week_earn_the_consistency_award(
    xp: XPService, context: DataContext
) -> None:
    monday = TODAY - timedelta(days=2)
    for offset in range(3):
        _record(context, title=f"Day {offset}", day=monday + timedelta(days=offset))

    xp.sync()

    weekly = [event for event in context.xp.list_all() if event.rule == CONSISTENT_WEEK]
    assert [event.points for event in weekly] == [CONSISTENT_WEEK_POINTS]


def test_two_active_days_in_a_week_do_not(xp: XPService, context: DataContext) -> None:
    monday = TODAY - timedelta(days=2)
    for offset in range(2):
        _record(context, title=f"Day {offset}", day=monday + timedelta(days=offset))

    xp.sync()

    assert [event for event in context.xp.list_all() if event.rule == CONSISTENT_WEEK] == []


def test_the_weekly_award_is_granted_once_however_many_sessions(
    xp: XPService, context: DataContext
) -> None:
    monday = TODAY - timedelta(days=2)
    for offset in range(5):
        for session in range(2):
            _record(
                context,
                title=f"Day {offset} session {session}",
                day=monday + timedelta(days=offset),
            )

    xp.sync()

    weekly = [event for event in context.xp.list_all() if event.rule == CONSISTENT_WEEK]
    assert len(weekly) == 1


def test_the_weekly_award_is_dated_to_the_day_it_was_earned(
    xp: XPService, context: DataContext
) -> None:
    monday = TODAY - timedelta(days=2)
    for offset in range(5):
        _record(context, title=f"Day {offset}", day=monday + timedelta(days=offset))

    xp.sync()

    weekly = next(e for e in context.xp.list_all() if e.rule == CONSISTENT_WEEK)
    assert weekly.occurred_on == monday + timedelta(days=2)


# --------------------------------------------------------- no double rewards


def test_syncing_twice_awards_nothing_the_second_time(
    xp: XPService, context: DataContext
) -> None:
    for offset in range(4):
        _record(context, title=f"Day {offset}", day=TODAY - timedelta(days=offset))

    first = xp.sync()
    before = context.xp.total()
    second = xp.sync()

    assert first.changed
    assert not second.changed
    assert context.xp.total() == before


def test_the_same_award_cannot_be_stored_twice(
    xp: XPService, context: DataContext
) -> None:
    activity = _record(context)
    xp.sync()

    stored = context.xp.list_for_source(f"activity:{activity.id}")[0]
    assert context.xp.award(stored.model_copy(update={"id": None})) is None
    assert len(context.xp.list_for_source(f"activity:{activity.id}")) == 3


# ------------------------------------------------- when the records change


def test_shortening_a_session_re_values_it(xp: XPService, context: DataContext) -> None:
    activity = _record(context, minutes=60)
    xp.sync()
    assert _points(context, activity)[SESSION_LENGTH] == MAX_LENGTH_POINTS

    context.activities.update(activity.model_copy(update={"duration_minutes": 10}))
    result = xp.sync()

    assert result.revalued == 1
    assert _points(context, activity)[SESSION_LENGTH] == 2


def test_renaming_a_session_renames_it_in_the_history(
    xp: XPService, context: DataContext
) -> None:
    activity = _record(context, title="Morning run")
    xp.sync()

    context.activities.update(activity.model_copy(update={"title": "Evening run"}))
    xp.sync()

    assert {event.detail for event in context.xp.list_for_source(f"activity:{activity.id}")} == {
        "Evening run"
    }


def test_deleting_a_session_takes_its_experience_with_it(
    xp: XPService, context: DataContext
) -> None:
    kept = _record(context, title="Kept", kind="run", day=TODAY - timedelta(days=1))
    removed = _record(context, title="Removed", kind="walk")
    xp.sync()
    before = context.xp.total()

    context.activities.delete(removed.id)

    assert context.xp.list_for_source(f"activity:{removed.id}") == []
    assert context.xp.total() < before
    assert context.xp.list_for_source(f"activity:{kept.id}")


def test_a_week_that_stops_qualifying_loses_its_award(
    xp: XPService, context: DataContext
) -> None:
    monday = TODAY - timedelta(days=2)
    days = [
        _record(context, title=f"Day {offset}", day=monday + timedelta(days=offset))
        for offset in range(3)
    ]
    xp.sync()
    assert any(event.rule == CONSISTENT_WEEK for event in context.xp.list_all())

    context.activities.delete(days[-1].id)
    result = xp.sync()

    assert result.revoked == 1
    assert not any(event.rule == CONSISTENT_WEEK for event in context.xp.list_all())


# ---------------------------------------------------------------- the ladder


def test_the_ladder_starts_at_nothing_and_each_step_costs_more() -> None:
    assert xp_for_level(1) == 0
    steps = [xp_for_level(level + 1) - xp_for_level(level) for level in range(1, 6)]
    assert steps == sorted(steps)
    assert len(set(steps)) == len(steps)


@pytest.mark.parametrize(
    ("total", "expected"),
    [(0, 1), (149, 1), (150, 2), (349, 2), (350, 3), (9_350, 18)],
)
def test_a_total_of_experience_places_someone_on_a_level(total: int, expected: int) -> None:
    assert level_for_xp(total) == expected


def test_every_level_has_something_to_call_it() -> None:
    assert level_title(1)
    assert level_title(99) == "Level 99"


def test_the_standing_reports_how_far_through_a_level_it_is(
    xp: XPService, context: DataContext
) -> None:
    for offset in range(6):
        _record(context, title=f"Day {offset}", day=TODAY - timedelta(days=offset))
    xp.sync()

    standing = xp.standing()
    assert standing.floor_xp <= standing.total_xp < standing.next_xp
    assert 0.0 <= standing.fraction <= 1.0
    assert standing.remaining == standing.next_xp - standing.total_xp


# ------------------------------------------------------------- level history


def test_a_level_is_dated_by_the_day_the_total_crossed_it(
    xp: XPService, context: DataContext
) -> None:
    """Not by the day the ledger happened to be reconciled."""
    for offset in range(10):
        _record(
            context,
            title=f"Day {offset}",
            kind="run",
            minutes=60,
            day=TODAY - timedelta(days=offset),
        )

    xp.sync()

    milestone = context.levels.get(2)
    assert milestone is not None
    assert milestone.reached_on < TODAY
    assert milestone.total_xp >= xp_for_level(2)


def test_a_level_already_reached_is_not_re_dated(
    xp: XPService, context: DataContext
) -> None:
    for offset in range(10):
        _record(context, title=f"Day {offset}", minutes=60, day=TODAY - timedelta(days=offset))
    xp.sync()
    first = context.levels.get(2)

    _record(context, title="Another", kind="walk", minutes=60, day=TODAY)
    second_sync = xp.sync()

    assert context.levels.get(2) == first
    assert 2 not in second_sync.levels_reached


def test_a_level_reached_stays_reached_when_a_session_is_deleted(
    xp: XPService, context: DataContext
) -> None:
    """The day was real. The experience goes; the record of the day does not."""
    recorded = [
        _record(context, title=f"Day {offset}", minutes=60, day=TODAY - timedelta(days=offset))
        for offset in range(10)
    ]
    xp.sync()
    assert context.levels.highest() >= 2

    for activity in recorded:
        context.activities.delete(activity.id)
    xp.sync()

    assert context.xp.total() == 0
    assert context.levels.highest() >= 2


# ------------------------------------------------- awards from elsewhere


def test_an_outside_award_is_granted_once(xp: XPService, context: DataContext) -> None:
    first = xp.award_once(
        rule="achievement_unlocked",
        points=50,
        detail="First Steps",
        source_key="achievement:first_steps",
        day=TODAY,
    )
    second = xp.award_once(
        rule="achievement_unlocked",
        points=50,
        detail="First Steps",
        source_key="achievement:first_steps",
        day=TODAY,
    )

    assert first is not None
    assert second is None
    assert context.xp.total() == 50


def test_an_outside_award_survives_a_sync(xp: XPService, context: DataContext) -> None:
    """Reconciliation owns the session awards and nothing else."""
    _record(context)
    xp.sync()
    xp.award_once(
        rule="quest_completed",
        points=30,
        detail="Three sessions this week",
        source_key="quest:1",
        day=TODAY,
    )
    before = context.xp.total()

    xp.sync()

    assert context.xp.total() == before


def test_an_outside_award_cannot_claim_a_reconciled_source(xp: XPService) -> None:
    with pytest.raises(ValueError, match="reconciled"):
        xp.award_once(
            rule="quest_completed",
            points=30,
            detail="Sneaky",
            source_key="activity:1",
            day=TODAY,
        )


# ---------------------------------------------------------------- the report


def test_the_overview_reports_today_this_week_and_the_history(
    xp: XPService, context: DataContext
) -> None:
    _record(context, title="Today", day=TODAY)
    _record(context, title="Last month", kind="walk", day=TODAY - timedelta(days=40))
    xp.sync()

    overview = xp.overview(today=TODAY)

    assert overview.today_points > 0
    assert overview.week_points >= overview.today_points
    assert overview.standing.total_xp > overview.week_points
    assert len(overview.daily) == 14
    assert overview.daily[-1][0] == TODAY
    assert overview.has_history


def test_every_ledger_entry_can_be_read_in_words(
    xp: XPService, context: DataContext
) -> None:
    _record(context, title="Morning run")
    xp.sync()

    entries = xp.overview(today=TODAY).entries

    assert entries
    for entry in entries:
        assert entry.label and not entry.label.islower()
        assert entry.points_display.startswith("+")
    assert {entry.detail for entry in entries} == {"Morning run"}


def test_the_rule_book_is_the_whole_rule_book(
    xp: XPService, context: DataContext
) -> None:
    """Every rule that can pay out is one the page can print."""
    _record(context, kind="strength", minutes=60)
    xp.sync()

    printed = {rule.code for rule in XP_RULES}
    assert {event.rule for event in context.xp.list_all()} <= printed
    assert {total.rule.code for total in xp.overview(today=TODAY).rule_totals} == printed


# --------------------------------------------------------------- persistence


def test_experience_survives_closing_the_application(data_dir: Path) -> None:
    path = data_dir / "pulse.db"
    first = Database(path)
    first.connect()
    migrate(first)
    context = DataContext(first)
    _record(context, minutes=45)
    XPService(context).sync()
    earned = context.xp.total()
    level = XPService(context).standing().level
    first.close()

    second = Database(path)
    second.connect()
    reopened = DataContext(second)
    try:
        assert reopened.xp.total() == earned
        assert XPService(reopened).standing().level == level
        assert XPService(reopened).sync().changed is False
    finally:
        second.close()
