"""Personal quests: challenges the student chooses, and can decline.

A quest is not an instruction. Everything here is offered and can be turned
down in one click, written by the student themselves, edited afterwards, or
removed - and nothing anywhere nags about one that was not finished.

Three rules hold the module together.

**A quest counts from when it was taken on.** The window opens on the day it
is accepted, so a challenge cannot be completed by sessions recorded last
month. That is what makes finishing one mean something.

**What Pulse cannot count, it does not pretend to.** "Explore a recreational
sport" is a sport session and can be counted; "try something you have never
done" is a kind of activity that does not appear in the records before the
quest started, and can also be counted. Anything else is a manual quest: the
student records the step, with the day and a note, and that record is the
progress.

**A window that runs out is not a failure.** A quest whose end date has passed
is shown as ended, with what was done, and can be taken on again. Nothing is
deducted and nothing is scored.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import iso_now
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity, Quest, QuestStep
from pulse.services.catalog import ACTIVITY_TYPES, activity_type as activity_type_info
from pulse.services.xp_service import QUEST_COMPLETED, XPService

logger = get_logger(__name__)

# ------------------------------------------------------------- the metrics

#: Sessions recorded inside the window.
SESSIONS: Final[str] = "sessions"
#: Minutes recorded inside the window.
MINUTES: Final[str] = "minutes"
#: Separate days carrying a session inside the window.
ACTIVE_DAYS: Final[str] = "active_days"
#: Kinds of activity recorded inside the window and never before it.
NEW_KINDS: Final[str] = "new_kinds"
#: Steps the student records themselves.
MANUAL: Final[str] = "manual"

#: ``(label, key)`` for the quest form, in the order it should offer them.
METRIC_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Sessions recorded", SESSIONS),
    ("Minutes recorded", MINUTES),
    ("Separate days", ACTIVE_DAYS),
    ("Kinds of activity never tried before", NEW_KINDS),
    ("Steps I mark off myself", MANUAL),
)

_UNITS: Final[dict[str, tuple[str, str]]] = {
    SESSIONS: ("session", "sessions"),
    MINUTES: ("minute", "minutes"),
    ACTIVE_DAYS: ("day", "days"),
    NEW_KINDS: ("new kind", "new kinds"),
    MANUAL: ("step", "steps"),
}

#: Statuses, as the database stores them.
OFFERED: Final[str] = "offered"
ACTIVE: Final[str] = "active"
COMPLETED: Final[str] = "completed"
DECLINED: Final[str] = "declined"

#: How many suggestions sit on the board at once.
MAX_SUGGESTIONS: Final[int] = 3


def _inside(quest: Quest, day: date) -> bool:
    """True when a day falls inside the quest's window, which may be open."""
    if quest.starts_on is not None and day < quest.starts_on:
        return False
    return quest.ends_on is None or day <= quest.ends_on


def _window_length(quest: Quest) -> int | None:
    """How many days the quest ran for, from its own dates or its template."""
    if quest.starts_on is not None and quest.ends_on is not None:
        return (quest.ends_on - quest.starts_on).days + 1
    template = template_for(quest.template)
    return template.days if template else None


def unit_for(metric: str, count: int) -> str:
    """``session`` or ``sessions``, for whichever metric is being counted."""
    singular, plural = _UNITS.get(metric, _UNITS[MANUAL])
    return singular if count == 1 else plural


@dataclass(frozen=True, slots=True)
class QuestTemplate:
    """A suggestion. Offered once; turned down, it is not offered again."""

    code: str
    title: str
    detail: str
    metric: str
    target: int
    days: int
    xp_reward: int
    activity_type: str | None = None
    #: Only suggest this when there is a kind of activity left to try.
    needs_untried_kind: bool = False

    def as_quest(self) -> Quest:
        return Quest(
            title=self.title,
            detail=self.detail,
            metric=self.metric,
            target=self.target,
            activity_type=self.activity_type,
            status=OFFERED,
            template=self.code,
            xp_reward=self.xp_reward,
        )


QUEST_TEMPLATES: Final[tuple[QuestTemplate, ...]] = (
    QuestTemplate(
        "three_sessions",
        "Three sessions this week",
        "Any three sessions, of any kind, inside seven days of taking this on.",
        SESSIONS,
        3,
        7,
        30,
    ),
    QuestTemplate(
        "something_untried",
        "Try something you have not tried",
        "Record a kind of activity that is nowhere in your records yet.",
        NEW_KINDS,
        1,
        14,
        40,
        needs_untried_kind=True,
    ),
    QuestTemplate(
        "movement_breaks",
        "A break on three days",
        "Record a study break on three separate days. Ten minutes counts.",
        ACTIVE_DAYS,
        3,
        7,
        30,
        activity_type="study_break",
    ),
    QuestTemplate(
        "recreational_sport",
        "Play something",
        "Record one session of sport - a game with other people, not a workout.",
        SESSIONS,
        1,
        14,
        25,
        activity_type="sport",
    ),
    QuestTemplate(
        "mobility_fortnight",
        "Three mobility sessions",
        "Three mobility sessions inside a fortnight. Recovery is training.",
        SESSIONS,
        3,
        14,
        30,
        activity_type="mobility",
    ),
    QuestTemplate(
        "easy_hour",
        "An easy hour",
        "Sixty minutes of movement this week, however it is split up.",
        MINUTES,
        60,
        7,
        25,
    ),
)

_TEMPLATES_BY_CODE: Final[dict[str, QuestTemplate]] = {
    item.code: item for item in QUEST_TEMPLATES
}


def template_for(code: str | None) -> QuestTemplate | None:
    return _TEMPLATES_BY_CODE.get(code or "")


# ----------------------------------------------------------- view models


@dataclass(frozen=True, slots=True)
class QuestCard:
    """One quest, with how far the records - or the student - have got."""

    quest: Quest
    current: int
    steps: tuple[QuestStep, ...] = ()
    today: date | None = None

    @property
    def id(self) -> int | None:
        return self.quest.id

    @property
    def title(self) -> str:
        return self.quest.title

    @property
    def target(self) -> int:
        return self.quest.target

    @property
    def is_complete(self) -> bool:
        return self.quest.is_complete

    @property
    def is_offered(self) -> bool:
        return self.quest.status == OFFERED

    @property
    def can_log(self) -> bool:
        """Only a manual quest is marked off by hand."""
        return self.quest.metric == MANUAL and self.quest.is_active

    @property
    def fraction(self) -> float:
        if self.is_complete:
            return 1.0
        return min(1.0, max(0.0, self.current / max(1, self.target)))

    @property
    def progress_display(self) -> str:
        unit = unit_for(self.quest.metric, self.target)
        return f"{min(self.current, self.target)} of {self.target} {unit}"

    @property
    def remaining(self) -> int:
        return max(0, self.target - self.current)

    @property
    def days_left(self) -> int | None:
        """Days until the window closes, or ``None`` when there is no window."""
        if self.quest.ends_on is None or self.today is None:
            return None
        return (self.quest.ends_on - self.today).days

    @property
    def has_ended(self) -> bool:
        left = self.days_left
        return not self.is_complete and left is not None and left < 0

    @property
    def window_display(self) -> str:
        """What is left of the window, in words."""
        if self.is_complete:
            return "Finished"
        left = self.days_left
        if left is None:
            return "No deadline"
        if left < 0:
            return "The window has passed"
        if left == 0:
            return "Last day"
        return f"{left} {'day' if left == 1 else 'days'} left"

    @property
    def reward_display(self) -> str:
        return f"+{self.quest.xp_reward} XP" if self.quest.xp_reward else "No XP"

    @property
    def counted_from(self) -> str:
        """Where the number comes from, said plainly."""
        if self.quest.metric == MANUAL:
            return "Marked off by you"
        kind = self.quest.activity_type
        named = activity_type_info(kind).label.lower() if kind else "any"
        return f"Counted from your records ({named})"


@dataclass(frozen=True, slots=True)
class QuestBoard:
    """Everything the quest section renders, read in one pass."""

    active: tuple[QuestCard, ...] = ()
    suggested: tuple[QuestCard, ...] = ()
    completed: tuple[QuestCard, ...] = ()
    ended: tuple[QuestCard, ...] = ()

    @property
    def has_any(self) -> bool:
        return bool(self.active or self.suggested or self.completed or self.ended)

    @property
    def is_empty(self) -> bool:
        return not self.has_any

    @property
    def summary(self) -> str:
        taken = len(self.active)
        done = len(self.completed)
        if not taken and not done:
            return "Nothing taken on yet"
        parts = []
        if taken:
            parts.append(f"{taken} on the go")
        if done:
            parts.append(f"{done} finished")
        return ", ".join(parts)


@dataclass(frozen=True, slots=True)
class QuestResult:
    """What one review finished. Nothing finished is the normal case."""

    completed: tuple[Quest, ...] = ()
    points: int = 0
    levels_reached: tuple[int, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return bool(self.completed)


class QuestService:
    """Offers, accepts, counts and finishes personal quests."""

    def __init__(self, data: DataContext, xp: XPService) -> None:
        self._data = data
        self._xp = xp

    # ----------------------------------------------------------- suggesting

    def suggest(self) -> tuple[Quest, ...]:
        """Put a few suggestions on the board, without repeating any.

        A suggestion that was turned down keeps its row, so it is never
        offered a second time: declining is a decision, not a snooze.
        """
        offered = self._data.quests.count_with_status(OFFERED)
        if offered >= MAX_SUGGESTIONS:
            return ()
        seen = self._data.quests.templates_seen()
        untried = self._untried_kinds()

        added: list[Quest] = []
        for template in QUEST_TEMPLATES:
            if offered + len(added) >= MAX_SUGGESTIONS:
                break
            if template.code in seen:
                continue
            if template.needs_untried_kind and not untried:
                continue
            added.append(self._data.quests.add(template.as_quest()))
        if added:
            logger.debug("Quests suggested: %s", ", ".join(q.title for q in added))
        return tuple(added)

    def _untried_kinds(self) -> set[str]:
        recorded = {item.activity_type for item in self._data.activities.list_filtered()}
        return {info.key for info in ACTIVITY_TYPES if info.key != "other"} - recorded

    # ------------------------------------------------------------- the board

    def board(self, *, today: date) -> QuestBoard:
        """Every quest, sorted into what is on, offered, done and ended."""
        quests = self._data.quests.list_all()
        cards = [self._card(quest, today=today) for quest in quests]
        active = [card for card in cards if card.quest.is_active and not card.has_ended]
        return QuestBoard(
            active=tuple(sorted(active, key=lambda card: (card.days_left is None, card.days_left or 0))),
            suggested=tuple(card for card in cards if card.is_offered),
            completed=tuple(
                sorted(
                    (card for card in cards if card.is_complete),
                    key=lambda card: card.quest.completed_at or "",
                    reverse=True,
                )
            ),
            ended=tuple(card for card in cards if card.has_ended and card.quest.is_active),
        )

    def card(self, quest_id: int, *, today: date) -> QuestCard | None:
        quest = self._data.quests.get(quest_id)
        return self._card(quest, today=today) if quest is not None else None

    def _card(self, quest: Quest, *, today: date) -> QuestCard:
        steps = (
            tuple(self._data.quest_steps.list_for_quest(quest.id))
            if quest.id is not None and quest.metric == MANUAL
            else ()
        )
        return QuestCard(
            quest=quest,
            current=self.progress(quest, steps=steps),
            steps=steps,
            today=today,
        )

    # ---------------------------------------------------------- the counting

    def progress(self, quest: Quest, *, steps: tuple[QuestStep, ...] | None = None) -> int:
        """How far the records - or the student - have got with one quest.

        An offered quest has no window yet, so it has no progress: the point
        of taking one on is that the counting starts then.
        """
        if quest.status == OFFERED:
            return 0
        if quest.metric == MANUAL:
            recorded = (
                steps
                if steps is not None
                else tuple(self._data.quest_steps.list_for_quest(quest.id or 0))
            )
            return sum(step.amount for step in recorded if _inside(quest, step.recorded_on))

        inside, before = self._split_records(quest)
        if quest.metric == MINUTES:
            return sum(item.duration_minutes for item in inside)
        if quest.metric == ACTIVE_DAYS:
            return len({item.occurred_on for item in inside})
        if quest.metric == NEW_KINDS:
            tried = {item.activity_type for item in before}
            return len({item.activity_type for item in inside} - tried)
        return len(inside)

    def _split_records(self, quest: Quest) -> tuple[list[Activity], list[Activity]]:
        """The sessions inside the quest's window, and those before it."""
        start = quest.starts_on
        end = quest.ends_on
        inside: list[Activity] = []
        before: list[Activity] = []
        for item in self._data.activities.list_filtered():
            if quest.activity_type and item.activity_type != quest.activity_type:
                continue
            if start is not None and item.occurred_on < start:
                before.append(item)
                continue
            if end is not None and item.occurred_on > end:
                continue
            inside.append(item)
        return inside, before

    # ---------------------------------------------------------------- writes

    def accept(self, quest_id: int, *, today: date) -> Quest | None:
        """Take a quest on. The window opens now, not when it was offered."""
        quest = self._data.quests.get(quest_id)
        if quest is None or quest.status not in {OFFERED, DECLINED}:
            return quest
        template = template_for(quest.template)
        ends_on = today + timedelta(days=template.days - 1) if template else quest.ends_on
        accepted = self._data.quests.set_status(
            quest_id,
            ACTIVE,
            accepted_at=iso_now(),
            starts_on=today,
            ends_on=ends_on,
        )
        if accepted is not None:
            logger.info("Quest accepted: %s", accepted.title)
        return accepted

    def restart(self, quest_id: int, *, today: date) -> Quest | None:
        """Take on again a quest whose window ran out.

        The window opens again from today and keeps its original length, so
        the counting starts from now; steps recorded under the old window stay
        on the record but no longer count towards this one. A quest that ran
        out is not a failure, and taking it on again is not a punishment.
        """
        quest = self._data.quests.get(quest_id)
        if quest is None or quest.is_complete:
            return quest
        length = _window_length(quest)
        return self._data.quests.set_status(
            quest_id,
            ACTIVE,
            accepted_at=iso_now(),
            starts_on=today,
            ends_on=today + timedelta(days=length - 1) if length else None,
        )

    def decline(self, quest_id: int) -> Quest | None:
        """Turn a suggestion down. It is not offered again."""
        return self._data.quests.set_status(quest_id, DECLINED)

    def create(self, quest: Quest, *, today: date) -> Quest:
        """Write a quest the student made up, already taken on."""
        prepared = quest.model_copy(
            update={
                "status": ACTIVE,
                "template": None,
                "starts_on": quest.starts_on or today,
            }
        )
        saved = self._data.quests.add(prepared)
        if saved.id is not None:
            self._data.quests.set_status(
                saved.id,
                ACTIVE,
                accepted_at=iso_now(),
                starts_on=prepared.starts_on,
            )
        logger.info("Quest created: %s", saved.title)
        return self._data.quests.get(saved.id or 0) or saved

    def update(self, quest: Quest) -> Quest:
        """Change a quest already taken on. They are meant to be adaptable."""
        return self._data.quests.save(quest)

    def remove(self, quest_id: int) -> bool:
        """Take a quest off the board entirely, steps and all."""
        return self._data.quests.delete(quest_id)

    def log_step(
        self,
        quest_id: int,
        *,
        day: date,
        note: str | None = None,
        amount: int = 1,
    ) -> QuestStep | None:
        """Record a step against a quest Pulse cannot count on its own."""
        quest = self._data.quests.get(quest_id)
        if quest is None or quest.metric != MANUAL or not quest.is_active:
            return None
        return self._data.quest_steps.add(
            QuestStep(quest_id=quest_id, recorded_on=day, amount=amount, note=note)
        )

    # ---------------------------------------------------------------- review

    def review(self, *, today: date) -> QuestResult:
        """Finish every quest the records have met, and pay for it once."""
        finished: list[Quest] = []
        points = 0
        for quest in self._data.quests.list_with_status(ACTIVE):
            if quest.id is None:
                continue  # pragma: no cover - stored rows carry an id
            card = self._card(quest, today=today)
            if card.has_ended or card.current < quest.target:
                continue
            completed = self._data.quests.set_status(
                quest.id, COMPLETED, completed_at=iso_now()
            )
            if completed is None:  # pragma: no cover - the row was just read
                continue
            finished.append(completed)
            points += self._pay(completed, today)

        reached = self._xp.record_levels() if points else ()
        if finished:
            logger.info("Quests finished: %s", ", ".join(q.title for q in finished))
        return QuestResult(completed=tuple(finished), points=points, levels_reached=reached)

    def _pay(self, quest: Quest, today: date) -> int:
        if quest.xp_reward <= 0:
            return 0
        event = self._xp.award_once(
            rule=QUEST_COMPLETED,
            points=quest.xp_reward,
            detail=quest.title,
            source_key=f"quest:{quest.id}",
            day=today,
        )
        return event.points if event is not None else 0
