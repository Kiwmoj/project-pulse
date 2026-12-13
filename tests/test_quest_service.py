"""Personal quests: taking one on, counting it, finishing it, turning it down.

The service is the only thing that can complete a quest, and it only does so
from records inside the quest's own window - so most of these tests are about
what does *not* count.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from pulse.data.context import DataContext
from pulse.data.database import Database
from pulse.data.migrations import migrate
from pulse.data.models import Activity, Quest
from pulse.services.quest_service import (
    ACTIVE,
    COMPLETED,
    DECLINED,
    MANUAL,
    MAX_SUGGESTIONS,
    OFFERED,
    QUEST_TEMPLATES,
    QuestService,
    unit_for,
)
from pulse.services.xp_service import QUEST_COMPLETED, XPService

TODAY = date(2026, 3, 11)  # a Wednesday


@pytest.fixture
def xp(context: DataContext) -> XPService:
    return XPService(context)


@pytest.fixture
def quests(context: DataContext, xp: XPService) -> QuestService:
    return QuestService(context, xp)


def _record(
    context: DataContext,
    *,
    title: str = "Morning run",
    kind: str = "run",
    minutes: int = 30,
    day: date = TODAY,
) -> Activity:
    return context.activities.add(
        Activity(
            title=title,
            activity_type=kind,
            occurred_on=day,
            duration_minutes=minutes,
        )
    )


def _take_on(quests: QuestService, quest: Quest, *, today: date = TODAY) -> Quest:
    taken = quests.accept(quest.id or 0, today=today)
    assert taken is not None
    return taken


def _own_quest(quests: QuestService, **fields) -> Quest:
    defaults = {
        "title": "Three swims",
        "metric": "sessions",
        "target": 3,
        "ends_on": TODAY + timedelta(days=6),
    }
    defaults.update(fields)
    return quests.create(Quest(**defaults), today=fields.pop("today", TODAY))


# ------------------------------------------------------------- suggesting


def test_a_few_suggestions_are_offered_not_all_of_them(quests: QuestService) -> None:
    offered = quests.suggest()

    assert len(offered) == MAX_SUGGESTIONS
    assert len(QUEST_TEMPLATES) > MAX_SUGGESTIONS
    assert all(quest.status == OFFERED for quest in offered)


def test_suggesting_twice_does_not_offer_the_same_quest_twice(
    quests: QuestService, context: DataContext
) -> None:
    quests.suggest()

    assert quests.suggest() == ()
    assert context.quests.count() == MAX_SUGGESTIONS


def test_a_quest_turned_down_is_never_offered_again(
    quests: QuestService, context: DataContext
) -> None:
    """Declining is a decision, not a snooze."""
    first = quests.suggest()[0]

    quests.decline(first.id or 0)
    quests.suggest()

    codes = [quest.template for quest in context.quests.list_all() if quest.status == OFFERED]
    assert first.template not in codes
    declined = context.quests.get(first.id or 0)
    assert declined is not None and declined.status == DECLINED


def test_a_suggestion_that_makes_no_sense_is_not_made(
    quests: QuestService, context: DataContext
) -> None:
    """"Try something you have not tried" needs something left to try."""
    from pulse.services.catalog import ACTIVITY_TYPES

    for info in ACTIVITY_TYPES:
        _record(context, title=info.label, kind=info.key, day=TODAY)

    offered = {quest.template for quest in quests.suggest()}

    assert "something_untried" not in offered


def test_a_suggestion_has_no_window_until_it_is_taken_on(
    quests: QuestService,
) -> None:
    offered = quests.suggest()[0]

    assert offered.starts_on is None
    assert offered.ends_on is None


# ------------------------------------------------------------- taking on


def test_taking_a_quest_on_opens_the_window_today(quests: QuestService) -> None:
    offered = quests.suggest()[0]

    taken = _take_on(quests, offered)

    assert taken.status == ACTIVE
    assert taken.starts_on == TODAY
    assert taken.ends_on is not None and taken.ends_on > TODAY
    assert taken.accepted_at


def test_what_was_recorded_before_does_not_count_towards_it(
    quests: QuestService, context: DataContext
) -> None:
    """The point of taking one on is that the counting starts then."""
    for index in range(5):
        _record(context, title=f"Old {index}", day=TODAY - timedelta(days=index + 1))
    offered = next(q for q in quests.suggest() if q.template == "three_sessions")

    taken = _take_on(quests, offered)

    assert quests.progress(taken) == 0
    assert not quests.review(today=TODAY).changed


def test_a_session_inside_the_window_counts(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(quests, next(q for q in quests.suggest() if q.template == "three_sessions"))

    _record(context, day=TODAY + timedelta(days=1))

    card = quests.card(taken.id or 0, today=TODAY + timedelta(days=1))
    assert card is not None
    assert card.current == 1
    assert card.progress_display == "1 of 3 sessions"
    assert card.remaining == 2


def test_a_session_after_the_window_does_not_count(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(quests, next(q for q in quests.suggest() if q.template == "three_sessions"))
    assert taken.ends_on is not None

    for index in range(3):
        _record(context, title=f"Late {index}", day=taken.ends_on + timedelta(days=index + 1))

    assert quests.progress(taken) == 0


def test_only_the_named_kind_counts_when_a_quest_names_one(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(
        quests, next(q for q in quests.suggest() if q.template == "movement_breaks")
    )
    _record(context, title="A run", kind="run", day=TODAY)
    assert quests.progress(taken) == 0

    _record(context, title="A walk round the block", kind="study_break", day=TODAY)

    assert quests.progress(taken) == 1


# --------------------------------------------------------- the metrics


def test_minutes_are_added_up(quests: QuestService, context: DataContext) -> None:
    quest = _own_quest(quests, title="An easy hour", metric="minutes", target=60)

    _record(context, minutes=25, day=TODAY)
    _record(context, title="Evening walk", minutes=40, day=TODAY + timedelta(days=1))

    assert quests.progress(quest) == 65


def test_separate_days_count_once_each(quests: QuestService, context: DataContext) -> None:
    quest = _own_quest(quests, title="Move on three days", metric="active_days", target=3)

    for index in range(4):
        _record(context, title=f"Session {index}", day=TODAY)
    _record(context, title="Another day", day=TODAY + timedelta(days=1))

    assert quests.progress(quest) == 2


def test_a_kind_already_in_the_records_is_not_a_new_kind(
    quests: QuestService, context: DataContext
) -> None:
    _record(context, title="Usual run", kind="run", day=TODAY - timedelta(days=5))
    quest = _own_quest(quests, title="Try something", metric="new_kinds", target=1)

    _record(context, title="Another run", kind="run", day=TODAY)
    assert quests.progress(quest) == 0

    _record(context, title="First ride", kind="cycle", day=TODAY)
    assert quests.progress(quest) == 1


def test_a_manual_quest_counts_the_steps_you_mark(
    quests: QuestService,
) -> None:
    quest = _own_quest(quests, title="Play badminton twice", metric=MANUAL, target=2)

    quests.log_step(quest.id or 0, day=TODAY, note="Borrowed a racket")

    card = quests.card(quest.id or 0, today=TODAY)
    assert card is not None
    assert card.current == 1
    assert card.can_log
    assert card.counted_from == "Marked off by you"
    assert card.steps[0].note == "Borrowed a racket"


def test_a_step_cannot_be_marked_on_a_quest_pulse_counts_itself(
    quests: QuestService,
) -> None:
    """Otherwise the number on the card would not match the records."""
    quest = _own_quest(quests, metric="sessions")

    assert quests.log_step(quest.id or 0, day=TODAY) is None
    card = quests.card(quest.id or 0, today=TODAY)
    assert card is not None and not card.can_log


# --------------------------------------------------------------- finishing


def test_meeting_the_target_finishes_the_quest_and_pays_once(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(quests, next(q for q in quests.suggest() if q.template == "three_sessions"))
    for index in range(3):
        _record(context, title=f"Session {index}", day=TODAY + timedelta(days=index))

    first = quests.review(today=TODAY + timedelta(days=2))
    second = quests.review(today=TODAY + timedelta(days=2))

    assert [quest.title for quest in first.completed] == [taken.title]
    assert first.points == taken.xp_reward
    assert not second.changed
    awards = [event for event in context.xp.list_all() if event.rule == QUEST_COMPLETED]
    assert len(awards) == 1
    assert awards[0].source_key == f"quest:{taken.id}"
    assert awards[0].detail == taken.title


def test_a_finished_quest_keeps_its_place_on_the_board(
    quests: QuestService, context: DataContext
) -> None:
    quest = _own_quest(quests, metric=MANUAL, target=1)
    quests.log_step(quest.id or 0, day=TODAY)
    quests.review(today=TODAY)

    board = quests.board(today=TODAY)

    assert [card.title for card in board.completed] == [quest.title]
    assert not board.active
    stored = context.quests.get(quest.id or 0)
    assert stored is not None and stored.status == COMPLETED and stored.completed_at


def test_a_quest_that_runs_out_is_not_finished_and_not_scored(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(quests, next(q for q in quests.suggest() if q.template == "three_sessions"))
    _record(context, day=TODAY)
    after = (taken.ends_on or TODAY) + timedelta(days=1)

    result = quests.review(today=after)
    board = quests.board(today=after)

    assert not result.changed
    assert [card.title for card in board.ended] == [taken.title]
    assert board.ended[0].window_display == "The window has passed"
    assert board.ended[0].current == 1
    assert context.xp.total() == 0


def test_a_quest_that_ran_out_can_be_taken_on_again_from_today(
    quests: QuestService, context: DataContext
) -> None:
    taken = _take_on(quests, next(q for q in quests.suggest() if q.template == "three_sessions"))
    _record(context, day=TODAY)
    after = (taken.ends_on or TODAY) + timedelta(days=30)

    again = quests.restart(taken.id or 0, today=after)

    assert again is not None
    assert again.starts_on == after
    assert again.ends_on == after + timedelta(days=6)
    assert quests.progress(again) == 0
    assert not quests.board(today=after).ended


# ------------------------------------------------------- the student's own


def test_a_quest_you_write_yourself_starts_straight_away(
    quests: QuestService,
) -> None:
    quest = _own_quest(quests, title="Swim twice a week")

    assert quest.status == ACTIVE
    assert quest.starts_on == TODAY
    assert quest.template is None
    assert quest.accepted_at


def test_a_quest_can_be_changed_after_it_was_taken_on(
    quests: QuestService,
) -> None:
    """Quests are meant to be adaptable, not fixed at the moment of taking."""
    quest = _own_quest(quests, title="Three swims", target=3)

    changed = quests.update(quest.model_copy(update={"target": 2, "title": "Two swims"}))

    assert changed.target == 2
    assert changed.title == "Two swims"
    assert changed.starts_on == quest.starts_on
    assert changed.status == ACTIVE


def test_removing_a_quest_takes_its_steps_with_it(
    quests: QuestService, context: DataContext
) -> None:
    quest = _own_quest(quests, metric=MANUAL, target=3)
    quests.log_step(quest.id or 0, day=TODAY)

    assert quests.remove(quest.id or 0)

    assert context.quests.get(quest.id or 0) is None
    assert context.quest_steps.count() == 0


def test_a_quest_with_no_deadline_simply_stays_open(quests: QuestService) -> None:
    quest = _own_quest(quests, title="Walk a hundred miles", metric="minutes",
                       target=600, ends_on=None)

    card = quests.card(quest.id or 0, today=TODAY + timedelta(days=400))

    assert card is not None
    assert card.days_left is None
    assert not card.has_ended
    assert card.window_display == "No deadline"


# ------------------------------------------------------------- the board


def test_the_board_says_what_is_on_and_what_is_done(
    quests: QuestService,
) -> None:
    done = _own_quest(quests, title="One step", metric=MANUAL, target=1)
    quests.log_step(done.id or 0, day=TODAY)
    quests.review(today=TODAY)
    _own_quest(quests, title="Still going", metric=MANUAL, target=4)
    quests.suggest()

    board = quests.board(today=TODAY)

    assert board.summary == "1 on the go, 1 finished"
    assert len(board.suggested) == MAX_SUGGESTIONS
    assert board.has_any


def test_the_board_puts_the_closest_deadline_first(quests: QuestService) -> None:
    _own_quest(quests, title="Later", ends_on=TODAY + timedelta(days=20))
    _own_quest(quests, title="Sooner", ends_on=TODAY + timedelta(days=2))

    board = quests.board(today=TODAY)

    assert [card.title for card in board.active] == ["Sooner", "Later"]


def test_an_empty_board_says_so(quests: QuestService) -> None:
    board = quests.board(today=TODAY)

    assert board.is_empty
    assert board.summary == "Nothing taken on yet"


# ------------------------------------------------------------- the words


def test_the_unit_follows_the_number() -> None:
    assert unit_for("sessions", 1) == "session"
    assert unit_for("sessions", 3) == "sessions"
    assert unit_for(MANUAL, 1) == "step"


def test_no_suggestion_asks_for_something_every_day() -> None:
    """A quest that needs every day is a quest that punishes a rest day."""
    for template in QUEST_TEMPLATES:
        if template.metric in {"sessions", "active_days", "new_kinds"}:
            # Never more sessions or days than the window has days in it.
            assert template.target < template.days
        words = f"{template.title} {template.detail}".lower()
        for forbidden in ("every day", "in a row", "streak", "daily"):
            assert forbidden not in words


def test_every_suggestion_can_be_turned_down(quests: QuestService) -> None:
    for quest in quests.suggest():
        assert quests.decline(quest.id or 0).status == DECLINED


# ------------------------------------------------------------ persistence


def test_a_quest_survives_closing_the_application(data_dir: Path) -> None:
    path = data_dir / "pulse.db"
    first = Database(path)
    first.connect()
    migrate(first)
    context = DataContext(first)
    service = QuestService(context, XPService(context))
    quest = service.create(
        Quest(title="Swim twice", metric=MANUAL, target=2, ends_on=TODAY + timedelta(days=6)),
        today=TODAY,
    )
    service.log_step(quest.id or 0, day=TODAY, note="First one")
    first.close()

    second = Database(path)
    second.connect()
    reopened = DataContext(second)
    try:
        board = QuestService(reopened, XPService(reopened)).board(today=TODAY)
        assert [card.title for card in board.active] == ["Swim twice"]
        assert board.active[0].current == 1
        assert board.active[0].steps[0].note == "First one"
    finally:
        second.close()
