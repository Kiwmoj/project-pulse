"""The achievement collection: rules over the records, and what they unlock.

Every test writes records and then asks the service what they earned, because
that is the only way an achievement is ever granted here - there is no method
that sets one by hand.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from pulse.data.context import DataContext
from pulse.data.database import Database
from pulse.data.migrations import migrate
from pulse.data.models import Achievement, Activity, Exercise, ExerciseSet, JournalEntry, Workout
from pulse.services.achievement_service import (
    ACHIEVEMENT_UNLOCKED,
    ACHIEVEMENTS,
    WEEK_DAYS,
    AchievementService,
    CollectionFilter,
)
from pulse.services.xp_service import XPService

TODAY = date(2026, 3, 11)  # a Wednesday
MONDAY = TODAY - timedelta(days=2)


@pytest.fixture
def xp(context: DataContext) -> XPService:
    return XPService(context)


@pytest.fixture
def service(context: DataContext, xp: XPService) -> AchievementService:
    return AchievementService(context, xp)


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


def _card(service: AchievementService, code: str):
    return next(card for card in service.collection().cards if card.code == code)


# --------------------------------------------------------------- catalogue


def test_the_catalogue_is_written_on_the_first_review(
    service: AchievementService, context: DataContext
) -> None:
    assert context.achievements.count() == 0

    service.review(today=TODAY)

    assert context.achievements.count() == len(ACHIEVEMENTS)
    assert {record.code for record in context.achievements.list_all()} == {
        definition.code for definition in ACHIEVEMENTS
    }


def test_re_writing_the_catalogue_keeps_what_was_earned(
    service: AchievementService, context: DataContext
) -> None:
    _record(context)
    service.review(today=TODAY)
    earned = context.achievements.get_by_code("first_steps")
    assert earned is not None and earned.is_unlocked

    service.ensure_catalogue()

    again = context.achievements.get_by_code("first_steps")
    assert again is not None
    assert again.unlocked_at == earned.unlocked_at
    assert again.achieved_on == earned.achieved_on


def test_a_row_from_an_older_build_is_left_alone_and_not_counted(
    service: AchievementService, context: DataContext
) -> None:
    """Nothing is deleted, and nothing with no rule left is shown."""
    context.achievements.add(
        Achievement(code="early_riser", title="Early Riser", category="movement")
    )

    service.review(today=TODAY)
    collection = service.collection()

    assert context.achievements.get_by_code("early_riser") is not None
    assert "early_riser" not in {card.code for card in collection.cards}
    assert collection.total == len(ACHIEVEMENTS)


# ------------------------------------------------------------- unlocking


def test_the_first_session_earns_first_steps_dated_to_that_session(
    service: AchievementService, context: DataContext
) -> None:
    _record(context, day=TODAY - timedelta(days=30))

    result = service.review(today=TODAY)

    assert "first_steps" in {record.code for record in result.unlocked}
    earned = context.achievements.get_by_code("first_steps")
    assert earned is not None
    assert earned.achieved_on == TODAY - timedelta(days=30)


def test_an_achievement_is_unlocked_once_and_paid_once(
    service: AchievementService, context: DataContext
) -> None:
    _record(context)
    first = service.review(today=TODAY)
    earned = context.xp.total()

    second = service.review(today=TODAY)

    assert first.changed
    assert not second.changed
    assert context.xp.total() == earned


def test_progress_is_reported_while_it_is_still_locked(
    service: AchievementService, context: DataContext
) -> None:
    for index, kind in enumerate(("run", "walk", "cycle")):
        _record(context, title=f"Session {index}", kind=kind, day=TODAY - timedelta(days=index))

    service.review(today=TODAY)
    card = _card(service, "explorer")

    assert not card.is_unlocked
    assert card.current == 3
    assert card.progress_display == "3 of 5"
    assert card.remaining == 2
    assert 0 < card.fraction < 1


def test_an_unlocked_card_shows_the_day_it_was_earned(
    service: AchievementService, context: DataContext
) -> None:
    _record(context, day=date(2026, 2, 2))

    service.review(today=TODAY)

    assert _card(service, "first_steps").progress_display == "Monday, 2 February 2026"


# ------------------------------------------------------- one rule at a time


def test_explorer_counts_kinds_rather_than_sessions(
    service: AchievementService, context: DataContext
) -> None:
    for index in range(8):
        _record(context, title=f"Run {index}", kind="run", day=TODAY - timedelta(days=index))
    service.review(today=TODAY)
    assert not _card(service, "explorer").is_unlocked

    for index, kind in enumerate(("walk", "cycle", "sport", "mobility")):
        _record(context, title=kind, kind=kind, day=TODAY - timedelta(days=index + 10))
    service.review(today=TODAY)

    assert _card(service, "explorer").is_unlocked


def test_the_weekend_counts_only_saturdays_and_sundays(
    service: AchievementService, context: DataContext
) -> None:
    saturday = MONDAY + timedelta(days=5)
    for week in range(4):
        _record(context, title=f"Weekend {week}", day=saturday - timedelta(weeks=week))
    for week in range(4):
        _record(context, title=f"Tuesday {week}", day=MONDAY + timedelta(days=1, weeks=-week))

    service.review(today=TODAY)

    assert _card(service, "weekend_explorer").is_unlocked


def test_a_consistent_week_counts_days_not_sessions(
    service: AchievementService, context: DataContext
) -> None:
    for session in range(6):
        _record(context, title=f"Session {session}", day=MONDAY)
    service.review(today=TODAY)
    assert not _card(service, "consistent_week").is_unlocked

    for offset in (1, 2):
        _record(context, title=f"Day {offset}", day=MONDAY + timedelta(days=offset))
    service.review(today=TODAY)

    card = _card(service, "consistent_week")
    assert card.is_unlocked
    assert card.record.achieved_on == MONDAY + timedelta(days=2)


def test_a_full_week_needs_five_days_and_the_catalogue_asks_for_no_more(
    service: AchievementService, context: DataContext
) -> None:
    """Five of seven. There is no achievement for never taking a day off."""
    for offset in range(5):
        _record(context, title=f"Day {offset}", day=MONDAY + timedelta(days=offset))

    service.review(today=TODAY)

    assert _card(service, "full_week").is_unlocked
    week_targets = [item.target for item in ACHIEVEMENTS if item.rule == WEEK_DAYS]
    assert max(week_targets) == 5


def test_following_a_plan_is_what_earns_the_training_journey(
    service: AchievementService, context: DataContext
) -> None:
    _record(context, title="On my own", kind="strength")
    service.review(today=TODAY)
    assert not _card(service, "training_journey").is_unlocked

    plan = context.workouts.add(Workout(name="Full body base", focus="strength"))
    _record(context, title="From the plan", kind="strength", workout_id=plan.id)
    service.review(today=TODAY)

    assert _card(service, "training_journey").is_unlocked


def test_writing_the_sets_down_is_what_earns_set_by_set(
    service: AchievementService, context: DataContext
) -> None:
    activity = _record(context, title="Lower body", kind="strength")
    service.review(today=TODAY)
    assert not _card(service, "set_by_set").is_unlocked

    exercise = context.exercises.add(Exercise(name="Goblet squat", muscle_group="legs"))
    context.exercise_sets.replace_for_activity(
        activity.id,
        [
            ExerciseSet(
                activity_id=activity.id,
                exercise_id=exercise.id,
                exercise_name="Goblet squat",
                set_number=1,
                reps=8,
                weight_kg=16.0,
            )
        ],
    )
    service.review(today=TODAY)

    assert _card(service, "set_by_set").is_unlocked


def test_recovery_sessions_count_towards_recovery(
    service: AchievementService, context: DataContext
) -> None:
    for index in range(4):
        _record(
            context,
            title=f"Mobility {index}",
            kind="mobility",
            day=TODAY - timedelta(days=index),
        )

    service.review(today=TODAY)

    assert _card(service, "recovery_counts").is_unlocked


def test_the_journal_counts_days_rather_than_entries(
    service: AchievementService, context: DataContext
) -> None:
    for index in range(6):
        context.journal.add(
            JournalEntry(entry_date=TODAY, body=f"Entry {index}", title="Same day")
        )
    service.review(today=TODAY)
    assert not _card(service, "reflective").is_unlocked

    for index in range(4):
        context.journal.add(
            JournalEntry(entry_date=TODAY - timedelta(days=index + 1), body="Another day")
        )
    service.review(today=TODAY)

    assert _card(service, "reflective").is_unlocked


def test_a_level_achievement_follows_the_ledger(
    service: AchievementService, context: DataContext, xp: XPService
) -> None:
    for offset in range(10):
        _record(context, title=f"Day {offset}", minutes=60, day=TODAY - timedelta(days=offset))
    xp.sync()

    service.review(today=TODAY)
    card = _card(service, "level_three")

    assert card.current == xp.standing().level
    if card.is_unlocked:
        assert card.record.achieved_on == context.levels.get(3).reached_on


def test_a_level_achievement_pays_no_experience(
    service: AchievementService, context: DataContext, xp: XPService
) -> None:
    """Experience for reaching a level would be experience for experience."""
    for item in ACHIEVEMENTS:
        if item.code.startswith("level_"):
            assert item.xp_reward == 0


# -------------------------------------------------------------- the reward


def test_unlocking_pays_experience_under_its_own_name(
    service: AchievementService, context: DataContext, xp: XPService
) -> None:
    _record(context)

    service.review(today=TODAY)

    awards = {
        event.source_key: event
        for event in context.xp.list_all()
        if event.rule == ACHIEVEMENT_UNLOCKED
    }
    assert "achievement:first_steps" in awards
    assert awards["achievement:first_steps"].points == 25
    assert awards["achievement:first_steps"].detail == "First Steps"


def test_the_reward_survives_a_reconciliation(
    service: AchievementService, context: DataContext, xp: XPService
) -> None:
    _record(context)
    xp.sync()
    service.review(today=TODAY)
    total = context.xp.total()

    xp.sync()

    assert context.xp.total() == total
    assert any(event.rule == ACHIEVEMENT_UNLOCKED for event in context.xp.list_all())


def test_an_achievement_stays_earned_when_the_records_go(
    service: AchievementService, context: DataContext
) -> None:
    """It was earned. Deleting the session does not unmake the day."""
    activity = _record(context)
    service.review(today=TODAY)

    context.activities.delete(activity.id)
    service.review(today=TODAY)

    assert _card(service, "first_steps").is_unlocked


# ---------------------------------------------------------- the collection


def test_the_collection_narrows_to_one_shelf(
    service: AchievementService, context: DataContext
) -> None:
    service.review(today=TODAY)

    shelf = service.collection(CollectionFilter(category="training"))

    assert shelf.cards
    assert {card.category for card in shelf.cards} == {"training"}
    assert shelf.total == len(ACHIEVEMENTS)


def test_the_collection_narrows_to_what_has_been_earned(
    service: AchievementService, context: DataContext
) -> None:
    _record(context)
    service.review(today=TODAY)

    earned = service.collection(CollectionFilter(unlocked_only=True))

    assert earned.cards
    assert all(card.is_unlocked for card in earned.cards)
    assert len(earned.cards) == earned.unlocked


def test_clearing_the_filter_shows_everything_again(
    service: AchievementService,
) -> None:
    service.review(today=TODAY)
    narrowed = CollectionFilter(category="movement", unlocked_only=True)

    assert narrowed.is_narrowed
    assert not narrowed.cleared().is_narrowed
    assert len(service.collection(narrowed.cleared()).cards) == len(ACHIEVEMENTS)


def test_the_shelf_counts_add_up_to_the_collection(
    service: AchievementService, context: DataContext
) -> None:
    _record(context)
    service.review(today=TODAY)
    collection = service.collection()

    assert sum(total for _info, _earned, total in collection.category_counts) == collection.total
    assert (
        sum(earned for _info, earned, _total in collection.category_counts)
        == collection.unlocked
    )


def test_the_newest_unlocks_come_back_first(
    service: AchievementService, context: DataContext
) -> None:
    _record(context, title="Old", day=TODAY - timedelta(days=60))
    service.review(today=TODAY)
    for index in range(9):
        _record(context, title=f"Recent {index}", day=TODAY - timedelta(days=index))
    service.review(today=TODAY)

    recent = service.recent(limit=2)

    assert len(recent) == 2
    days = [card.record.achieved_on for card in recent]
    assert days == sorted(days, reverse=True)


# --------------------------------------------------------------- the shape


def test_every_achievement_has_a_rule_a_target_and_words() -> None:
    for item in ACHIEVEMENTS:
        assert item.rule, item.code
        assert item.target >= 1
        assert item.description.endswith(".") or item.description.endswith("yours.")
        assert item.title


def test_no_achievement_rewards_going_without_rest() -> None:
    """A streak badge is a reason not to take a rest day, so there is none."""
    words = " ".join(f"{item.title} {item.description}" for item in ACHIEVEMENTS).lower()
    for forbidden in ("streak", "in a row", "every day", "consecutive", "seven days"):
        assert forbidden not in words


# --------------------------------------------------------------- persistence


def test_what_was_earned_survives_closing_the_application(data_dir: Path) -> None:
    path = data_dir / "pulse.db"
    first = Database(path)
    first.connect()
    migrate(first)
    context = DataContext(first)
    _record(context)
    AchievementService(context, XPService(context)).review(today=TODAY)
    earned = context.achievements.count_unlocked()
    first.close()

    second = Database(path)
    second.connect()
    reopened = DataContext(second)
    try:
        service = AchievementService(reopened, XPService(reopened))
        assert reopened.achievements.count_unlocked() == earned
        assert not service.review(today=TODAY).changed
    finally:
        second.close()
