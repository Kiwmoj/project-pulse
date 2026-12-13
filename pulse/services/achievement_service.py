"""The achievement collection: what has been earned, and what it would take.

An achievement here is a *rule over the records*, not a flag someone can set.
:data:`ACHIEVEMENTS` is the whole catalogue, defined in code; the database
keeps the one thing code cannot - whether the records have met the rule yet,
and on what day. :meth:`AchievementService.review` counts the records, unlocks
what has been met, and pays the experience that comes with it, once.

Two decisions are worth stating.

**Progress is shown while it is locked.** A card says "3 of 5 kinds" rather
than hiding behind a padlock, because an achievement whose rule is a secret
cannot be aimed at, and one that cannot be aimed at is a surprise rather than
a goal.

**Nothing here rewards not resting.** There is no streak achievement, no
seven-days-in-a-row, and no badge for the longest session: a week counts as
consistent at three days out of seven, and the catalogue tops out at five.
Rest days cost nothing because nothing counts them.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from typing import Final, Iterable

from pulse.core.datetime_utils import format_full_date
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Achievement, Activity
from pulse.services.xp_service import XPService

logger = get_logger(__name__)

#: The experience rule every unlocked achievement pays out under.
ACHIEVEMENT_UNLOCKED: Final[str] = "achievement_unlocked"

# --------------------------------------------------------------- the rules

#: Sessions recorded, of any kind.
SESSIONS: Final[str] = "sessions"
#: Kinds of activity recorded at least once.
DISTINCT_TYPES: Final[str] = "distinct_types"
#: Separate days carrying any activity.
ACTIVE_DAYS: Final[str] = "active_days"
#: Separate Saturdays and Sundays carrying activity.
WEEKEND_DAYS: Final[str] = "weekend_days"
#: The most separate days inside any one week.
WEEK_DAYS: Final[str] = "week_days"
#: Sessions started from one of the student's own plans.
PLANNED_SESSIONS: Final[str] = "planned_sessions"
#: Sessions with their sets written down.
LOGGED_SESSIONS: Final[str] = "logged_sessions"
#: Movements kept in the exercise catalogue.
CATALOGUE: Final[str] = "catalogue"
#: Mobility sessions recorded.
RECOVERY_SESSIONS: Final[str] = "recovery_sessions"
#: Days carrying a journal entry.
JOURNAL_DAYS: Final[str] = "journal_days"
#: The level the experience ledger adds up to.
LEVEL: Final[str] = "level"

#: Activity types that count as recovery work.
_RECOVERY_TYPES: Final[frozenset[str]] = frozenset({"mobility"})


@dataclass(frozen=True, slots=True)
class CategoryInfo:
    """One shelf of the collection."""

    key: str
    label: str
    icon: str


CATEGORIES: Final[tuple[CategoryInfo, ...]] = (
    CategoryInfo("movement", "Movement", "activity"),
    CategoryInfo("consistency", "Consistency", "schedule"),
    CategoryInfo("training", "Training", "training"),
    CategoryInfo("recovery", "Recovery", "mobility"),
    CategoryInfo("reflection", "Reflection", "journal"),
    CategoryInfo("progress", "Progress", "achievements"),
)

_CATEGORY_BY_KEY: Final[dict[str, CategoryInfo]] = {item.key: item for item in CATEGORIES}


def category(key: str) -> CategoryInfo:
    """Look up a shelf, falling back to Movement for anything unknown."""
    return _CATEGORY_BY_KEY.get(key, CATEGORIES[0])


@dataclass(frozen=True, slots=True)
class Definition:
    """One achievement, as the catalogue defines it."""

    code: str
    title: str
    description: str
    category: str
    rule: str
    target: int
    xp_reward: int

    def as_record(self, position: int) -> Achievement:
        return Achievement(
            code=self.code,
            title=self.title,
            description=self.description,
            category=self.category,
            rule=self.rule,
            target=self.target,
            xp_reward=self.xp_reward,
            position=position,
        )


#: The whole catalogue. Adding one is a line here and nothing else: the row is
#: written on the next start-up and unlocks itself from the records.
ACHIEVEMENTS: Final[tuple[Definition, ...]] = (
    Definition(
        "first_steps",
        "First Steps",
        "Record your first activity.",
        "movement",
        SESSIONS,
        1,
        25,
    ),
    Definition(
        "into_the_habit",
        "Into the Habit",
        "Record ten sessions.",
        "movement",
        SESSIONS,
        10,
        50,
    ),
    Definition(
        "fifty_recorded",
        "Fifty Recorded",
        "Record fifty sessions.",
        "movement",
        SESSIONS,
        50,
        100,
    ),
    Definition(
        "explorer",
        "Explorer",
        "Record five different kinds of activity.",
        "movement",
        DISTINCT_TYPES,
        5,
        75,
    ),
    Definition(
        "weekend_explorer",
        "Weekend Explorer",
        "Record activity on four weekend days.",
        "movement",
        WEEKEND_DAYS,
        4,
        50,
    ),
    Definition(
        "consistent_week",
        "A Consistent Week",
        "Move on three separate days inside one week.",
        "consistency",
        WEEK_DAYS,
        3,
        40,
    ),
    Definition(
        "full_week",
        "A Full Week",
        "Move on five separate days inside one week. Five, not seven - the "
        "other two are yours.",
        "consistency",
        WEEK_DAYS,
        5,
        60,
    ),
    Definition(
        "twenty_days",
        "Twenty Days",
        "Record activity on twenty separate days.",
        "consistency",
        ACTIVE_DAYS,
        20,
        80,
    ),
    Definition(
        "training_journey",
        "Training Journey",
        "Record a session from one of your own plans.",
        "training",
        PLANNED_SESSIONS,
        1,
        40,
    ),
    Definition(
        "plan_follower",
        "Plan Follower",
        "Record ten sessions from your plans.",
        "training",
        PLANNED_SESSIONS,
        10,
        70,
    ),
    Definition(
        "set_by_set",
        "Set by Set",
        "Write down the sets of a session, rather than only its length.",
        "training",
        LOGGED_SESSIONS,
        1,
        40,
    ),
    Definition(
        "movement_library",
        "A Movement Library",
        "Keep five movements in your exercise catalogue.",
        "training",
        CATALOGUE,
        5,
        40,
    ),
    Definition(
        "recovery_counts",
        "Recovery Counts",
        "Record four mobility sessions. Recovery is training.",
        "recovery",
        RECOVERY_SESSIONS,
        4,
        50,
    ),
    Definition(
        "reflective",
        "Reflective",
        "Write a journal entry on five separate days.",
        "reflection",
        JOURNAL_DAYS,
        5,
        40,
    ),
    Definition(
        "level_three",
        "Level Three",
        "Reach level three.",
        "progress",
        LEVEL,
        3,
        0,
    ),
    Definition(
        "level_five",
        "Level Five",
        "Reach level five.",
        "progress",
        LEVEL,
        5,
        0,
    ),
)

_BY_CODE: Final[dict[str, Definition]] = {item.code: item for item in ACHIEVEMENTS}


def definition_for(code: str) -> Definition | None:
    return _BY_CODE.get(code)


# ------------------------------------------------------------- view models


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    """What the records say about one rule.

    ``days`` holds the day the first unit arrived, the second, and so on, so
    an achievement can be dated by the record that completed it rather than by
    the day Pulse happened to look.
    """

    current: int
    days: tuple[date, ...] = ()

    def day_for(self, target: int) -> date | None:
        return self.days[target - 1] if 0 < target <= len(self.days) else None


NO_OUTCOME: Final[RuleOutcome] = RuleOutcome(current=0)


@dataclass(frozen=True, slots=True)
class AchievementCard:
    """One achievement, with how far the records have got towards it."""

    record: Achievement
    current: int

    @property
    def code(self) -> str:
        return self.record.code

    @property
    def title(self) -> str:
        return self.record.title

    @property
    def description(self) -> str:
        return self.record.description

    @property
    def category(self) -> str:
        return self.record.category

    @property
    def target(self) -> int:
        return self.record.target

    @property
    def is_unlocked(self) -> bool:
        return self.record.is_unlocked

    @property
    def fraction(self) -> float:
        if self.is_unlocked:
            return 1.0
        return min(1.0, max(0.0, self.current / max(1, self.target)))

    @property
    def progress_display(self) -> str:
        """``3 of 5`` while it is locked, and the day it was earned after."""
        if self.is_unlocked:
            if self.record.achieved_on is not None:
                return format_full_date(self.record.achieved_on)
            return "Earned"
        return f"{min(self.current, self.target)} of {self.target}"

    @property
    def remaining(self) -> int:
        return max(0, self.target - self.current)

    @property
    def reward_display(self) -> str:
        return f"+{self.record.xp_reward} XP" if self.record.xp_reward else "No XP"


@dataclass(frozen=True, slots=True)
class CollectionFilter:
    """Which shelf the collection is showing, and whether to hide what is done."""

    category: str | None = None
    unlocked_only: bool = False

    @property
    def is_narrowed(self) -> bool:
        return self.category is not None or self.unlocked_only

    def with_category(self, key: str | None) -> "CollectionFilter":
        return replace(self, category=None if key == self.category else key)

    def with_unlocked_only(self, only: bool) -> "CollectionFilter":
        return replace(self, unlocked_only=only)

    def cleared(self) -> "CollectionFilter":
        return CollectionFilter()


@dataclass(frozen=True, slots=True)
class Collection:
    """Everything the collection section renders, read in one pass."""

    cards: tuple[AchievementCard, ...] = ()
    unlocked: int = 0
    total: int = 0
    category_counts: tuple[tuple[CategoryInfo, int, int], ...] = ()
    filter: CollectionFilter = field(default_factory=CollectionFilter)

    @property
    def fraction(self) -> float:
        return self.unlocked / self.total if self.total else 0.0

    @property
    def is_empty(self) -> bool:
        return not self.cards

    @property
    def nothing_unlocked(self) -> bool:
        return self.unlocked == 0

    @property
    def summary(self) -> str:
        return f"{self.unlocked} of {self.total} earned"


@dataclass(frozen=True, slots=True)
class UnlockResult:
    """What one review changed. Nothing changed is the normal case."""

    unlocked: tuple[Achievement, ...] = ()
    points: int = 0
    levels_reached: tuple[int, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.unlocked)


class AchievementService:
    """Counts the records against the catalogue and unlocks what has been met."""

    def __init__(self, data: DataContext, xp: XPService) -> None:
        self._data = data
        self._xp = xp

    # ------------------------------------------------------------- catalogue

    def ensure_catalogue(self) -> None:
        """Write every definition, leaving what has been earned alone.

        Rows from an older build whose code is no longer in the catalogue are
        left exactly as they are. They are not shown, because there is no rule
        left to measure them against, and they are not deleted, because
        deleting a record of something earned is not this application's habit.
        """
        for position, definition in enumerate(ACHIEVEMENTS):
            self._data.achievements.ensure(definition.as_record(position))

    # ---------------------------------------------------------------- review

    def review(self, *, today: date) -> UnlockResult:
        """Unlock everything the records have earned, and pay for it once.

        Safe to call as often as a page is opened: an achievement already
        unlocked is left alone, and its experience cannot be paid twice
        because the award names the achievement it came from.
        """
        self.ensure_catalogue()
        outcomes = self.outcomes()

        unlocked: list[Achievement] = []
        points = 0
        for record in self._catalogue_rows():
            if record.is_unlocked or record.rule is None:
                continue
            outcome = outcomes.get(record.rule, NO_OUTCOME)
            if outcome.current < record.target:
                continue
            earned = outcome.day_for(record.target) or today
            stored = self._data.achievements.unlock(record.code, achieved_on=earned)
            if stored is None:  # pragma: no cover - the row was just read
                continue
            unlocked.append(stored)
            points += self._pay(stored, earned)

        reached: tuple[int, ...] = ()
        if points:
            # The experience just paid can cross a level, and the level
            # history is written from the ledger, so it is re-read here.
            reached = self._xp.record_levels()
        if unlocked:
            logger.info("Achievements unlocked: %s", ", ".join(a.code for a in unlocked))
        return UnlockResult(unlocked=tuple(unlocked), points=points, levels_reached=reached)

    def _pay(self, record: Achievement, earned: date) -> int:
        if record.xp_reward <= 0:
            return 0
        event = self._xp.award_once(
            rule=ACHIEVEMENT_UNLOCKED,
            points=record.xp_reward,
            detail=record.title,
            source_key=f"achievement:{record.code}",
            day=earned,
        )
        return event.points if event is not None else 0

    # ----------------------------------------------------------------- reads

    def collection(self, selection: CollectionFilter | None = None) -> Collection:
        """The whole shelf, narrowed to what the student asked to see."""
        chosen = selection or CollectionFilter()
        outcomes = self.outcomes()
        cards = tuple(
            AchievementCard(
                record=record,
                current=outcomes.get(record.rule or "", NO_OUTCOME).current,
            )
            for record in self._catalogue_rows()
        )
        shown = tuple(card for card in cards if _matches(card, chosen))
        return Collection(
            cards=shown,
            unlocked=sum(1 for card in cards if card.is_unlocked),
            total=len(cards),
            category_counts=_counts_by_category(cards),
            filter=chosen,
        )

    def recent(self, limit: int = 3) -> tuple[AchievementCard, ...]:
        """The newest unlocks, for a summary elsewhere."""
        collection = self.collection(CollectionFilter(unlocked_only=True))
        newest = sorted(
            collection.cards,
            key=lambda card: (card.record.achieved_on or date.min, card.record.id or 0),
            reverse=True,
        )
        return tuple(newest[: max(1, limit)])

    def _catalogue_rows(self) -> list[Achievement]:
        """Stored rows that the catalogue still has a rule for, in order."""
        rows = {record.code: record for record in self._data.achievements.list_all()}
        return [rows[code] for code in _BY_CODE if code in rows]

    # ------------------------------------------------------------- the rules

    def outcomes(self) -> dict[str, RuleOutcome]:
        """Every rule measured against the records, in one pass.

        One read of the sessions answers most of the rules, so they are
        counted together rather than one query at a time.
        """
        activities = sorted(
            self._data.activities.list_filtered(),
            key=lambda item: (item.occurred_on, item.id or 0),
        )
        return {
            SESSIONS: RuleOutcome(len(activities), tuple(a.occurred_on for a in activities)),
            DISTINCT_TYPES: _first_of_each(activities, lambda a: a.activity_type),
            ACTIVE_DAYS: _distinct_days(a.occurred_on for a in activities),
            WEEKEND_DAYS: _distinct_days(
                a.occurred_on for a in activities if a.occurred_on.weekday() >= 5
            ),
            WEEK_DAYS: _best_week(activities),
            PLANNED_SESSIONS: _days_of(a for a in activities if a.workout_id is not None),
            RECOVERY_SESSIONS: _days_of(
                a for a in activities if a.activity_type in _RECOVERY_TYPES
            ),
            LOGGED_SESSIONS: self._logged_sessions(activities),
            CATALOGUE: self._catalogue_size(),
            JOURNAL_DAYS: _as_outcome(self._data.journal.list_days()),
            LEVEL: self._level_outcome(activities),
        }

    def _logged_sessions(self, activities: list[Activity]) -> RuleOutcome:
        days = {activity.id: activity.occurred_on for activity in activities}
        logged = sorted(
            day
            for activity_id in self._data.exercise_sets.by_activity()
            if (day := days.get(activity_id)) is not None
        )
        return _as_outcome(logged)

    def _catalogue_size(self) -> RuleOutcome:
        days = sorted(
            date.fromisoformat(str(entry.created_at)[:10])
            for entry in self._data.exercises.list_all()
            if entry.created_at
        )
        return _as_outcome(days)

    def _level_outcome(self, activities: list[Activity]) -> RuleOutcome:
        """The level reached, dated by the day the ledger crossed each mark.

        Level one is where everyone starts, so it has no milestone of its own
        and takes the day of the first record instead - that way ``day_for``
        can be indexed by the level number like every other rule.
        """
        standing = self._xp.standing()
        first = activities[0].occurred_on if activities else None
        reached = {m.level: m.reached_on for m in self._data.levels.list_all()}
        days: list[date] = []
        for level in range(1, standing.level + 1):
            day = first if level == 1 else reached.get(level)
            if day is None:
                break
            days.append(day)
        return RuleOutcome(standing.level, tuple(days))


# --------------------------------------------------------------------- helpers


def _counts_by_category(
    cards: tuple[AchievementCard, ...],
) -> tuple[tuple[CategoryInfo, int, int], ...]:
    """``(shelf, earned, total)`` counted from the catalogue, not the table.

    The table can still hold rows from an older build whose rule is gone;
    counting them would put a total on the page that no card adds up to.
    """
    counted: list[tuple[CategoryInfo, int, int]] = []
    for info in CATEGORIES:
        shelf = [card for card in cards if card.category == info.key]
        counted.append((info, sum(1 for card in shelf if card.is_unlocked), len(shelf)))
    return tuple(counted)


def _matches(card: AchievementCard, chosen: CollectionFilter) -> bool:
    if chosen.category is not None and card.category != chosen.category:
        return False
    return card.is_unlocked or not chosen.unlocked_only


def _as_outcome(days: list[date]) -> RuleOutcome:
    ordered = tuple(sorted(days))
    return RuleOutcome(len(ordered), ordered)


def _days_of(activities: Iterable[Activity]) -> RuleOutcome:
    return _as_outcome([activity.occurred_on for activity in activities])


def _distinct_days(days: Iterable[date]) -> RuleOutcome:
    return _as_outcome(sorted(set(days)))


def _first_of_each(activities: list[Activity], key) -> RuleOutcome:
    """The day each distinct value first appeared, in the order they appeared."""
    seen: dict[str, date] = {}
    for activity in activities:
        seen.setdefault(key(activity), activity.occurred_on)
    return RuleOutcome(len(seen), tuple(seen.values()))


def _best_week(activities: list[Activity]) -> RuleOutcome:
    """The most separate days inside one week, and the days of that week.

    The week counted is the first one to reach each number, so an achievement
    for three days in a week is dated to the first week that managed it rather
    than to the best week ever.
    """
    weeks: dict[tuple[int, int], set[date]] = {}
    for activity in activities:
        iso = activity.occurred_on.isocalendar()
        weeks.setdefault((iso.year, iso.week), set()).add(activity.occurred_on)
    if not weeks:
        return NO_OUTCOME

    best = max(len(days) for days in weeks.values())
    days: list[date] = []
    for count in range(1, best + 1):
        qualifying = sorted(
            (sorted(week_days)[count - 1] for week_days in weeks.values() if len(week_days) >= count)
        )
        days.append(qualifying[0])
    return RuleOutcome(best, tuple(days))
