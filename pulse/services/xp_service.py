"""Experience points: the rules, the ledger and the level they add up to.

Three ideas hold this module together.

**Experience describes records, not effort.** Every award points at something
in the database - a session, a week of sessions - and :meth:`XPService.sync`
reconciles the ledger against those records rather than firing on a button
press. A database recorded before any of this existed therefore arrives with
the experience it earned, an edited session is re-valued, and a deleted one
takes its points with it.

**The rules are stated, not inferred.** :data:`XP_RULES` is the whole rule
book, and the Achievements page prints it. There is no hidden multiplier and
no bonus a student could only discover by accident. The last two rules are
paid from elsewhere - the collection and the quest board - but they are listed
here because this is the one place that claims to list everything.

**More is not better.** Time spent moving earns points up to an hour, and a
day's sessions are worth at most :data:`DAILY_SESSION_CAP` together. Past that
a session is still recorded in full - it simply stops being worth points. The
two awards that sit outside the cap are the ones a longer day cannot buy: a
kind of activity tried for the first time, and a week with movement on three
separate days.
Nothing here rewards training longer, training while hurt, or skipping a rest
day, and there is no penalty for a day off.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Final, Iterable

from pulse.core.datetime_utils import format_relative_date, week_bounds
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Activity, LevelMilestone, XPEvent

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class XPRule:
    """One rule in the rule book, as the student is shown it."""

    code: str
    label: str
    #: What earns it, in words.
    description: str
    #: What it pays, in words - a rule with a cap says so here.
    award: str


#: Recording a session at all. The base award, and the only one every session
#: earns, because recording is the habit the application is actually asking for.
SESSION_RECORDED: Final[str] = "session_recorded"
#: Minutes, up to an hour. Past that the session earns nothing further.
SESSION_LENGTH: Final[str] = "session_length"
#: A session started from a plan the student wrote.
PLANNED_SESSION: Final[str] = "planned_session"
#: The first session of a kind of activity, ever.
NEW_ACTIVITY_TYPE: Final[str] = "new_activity_type"
#: A week with movement on three separate days.
CONSISTENT_WEEK: Final[str] = "consistent_week"
#: An achievement the records have earned. Paid by the achievement service.
ACHIEVEMENT_UNLOCKED: Final[str] = "achievement_unlocked"
#: A quest taken on and seen through. Paid by the quest service.
QUEST_COMPLETED: Final[str] = "quest_completed"

XP_RULES: Final[tuple[XPRule, ...]] = (
    XPRule(
        SESSION_RECORDED,
        "Session recorded",
        "Write down anything you did - a walk, a lesson warm-up, a full session.",
        "20 XP each",
    ),
    XPRule(
        SESSION_LENGTH,
        "Time moving",
        "Minutes recorded against a session, counted up to one hour.",
        "1 XP per 5 minutes, up to 12 XP",
    ),
    XPRule(
        PLANNED_SESSION,
        "Followed a plan",
        "A session you started from one of your own training plans.",
        "15 XP each",
    ),
    XPRule(
        NEW_ACTIVITY_TYPE,
        "Something new",
        "The first time you record a kind of activity - a ride, a sport, mobility work.",
        "40 XP once per kind, outside the daily cap",
    ),
    XPRule(
        CONSISTENT_WEEK,
        "A consistent week",
        "Movement on three separate days inside one week. Three days, not seven.",
        "25 XP per week",
    ),
    XPRule(
        ACHIEVEMENT_UNLOCKED,
        "Achievement earned",
        "Each achievement in the collection pays once, on the day your records "
        "met it. The collection says what each one takes.",
        "25 to 100 XP each",
    ),
    XPRule(
        QUEST_COMPLETED,
        "Quest finished",
        "A challenge you chose to take on, and saw through inside its window.",
        "What the quest says",
    ),
)

_RULES_BY_CODE: Final[dict[str, XPRule]] = {rule.code: rule for rule in XP_RULES}

#: What one session is worth before its length is counted.
SESSION_POINTS: Final[int] = 20
#: One point per this many minutes.
MINUTES_PER_POINT: Final[int] = 5
#: The most a single session can earn for its length (one hour's worth).
MAX_LENGTH_POINTS: Final[int] = 12
#: What following one of your own plans adds.
PLANNED_POINTS: Final[int] = 15
#: What the first session of a kind is worth.
NEW_TYPE_POINTS: Final[int] = 40
#: What a week with three active days is worth.
CONSISTENT_WEEK_POINTS: Final[int] = 25
#: Days that must carry movement for a week to count as consistent.
CONSISTENT_WEEK_DAYS: Final[int] = 3
#: The most one day's sessions can be worth together, counting the awards for
#: recording a session, its length and following a plan. Sessions past this are
#: recorded in full and earn nothing, which is the point: a day of training
#: cannot be made more valuable by adding more of it.
DAILY_SESSION_CAP: Final[int] = 60

#: Source keys this service owns and will rewrite. Awards made by other parts
#: of Pulse - an unlocked achievement, a finished quest - use their own
#: prefixes and are left exactly as they were.
_MANAGED_PREFIXES: Final[tuple[str, ...]] = ("activity:", "week:")

#: The first step costs this, and every step after costs 50 more.
_FIRST_STEP: Final[int] = 150
_STEP_GROWTH: Final[int] = 50

_LEVEL_TITLES: Final[tuple[str, ...]] = (
    "Getting started",
    "Finding a rhythm",
    "Settling in",
    "Steady weeks",
    "Well practised",
    "Dependable",
    "Established",
    "Seasoned",
    "A consistent year",
    "The long game",
    "Hard to knock off",
    "Quietly relentless",
)

#: How many days of history the experience chart reads.
HISTORY_DAYS: Final[int] = 14
#: How many ledger entries the history list shows.
HISTORY_ENTRIES: Final[int] = 12


def rule_for(code: str) -> XPRule | None:
    """The rule book entry behind an award, when this service owns it."""
    return _RULES_BY_CODE.get(code)


def xp_for_level(level: int) -> int:
    """Total experience needed to be on ``level``.

    Level 1 costs nothing - everyone starts there. The first step up costs
    150, and each step after that costs 50 more than the one before, so
    progress stays visible early and still means something later.
    """
    if level <= 1:
        return 0
    steps = level - 1
    return _FIRST_STEP * steps + _STEP_GROWTH * steps * (steps - 1) // 2


def level_for_xp(total_xp: int) -> int:
    """The level a total of experience puts someone on."""
    level = 1
    while xp_for_level(level + 1) <= total_xp:
        level += 1
    return level


def level_title(level: int) -> str:
    """A name for a level, or just its number once the names run out."""
    if 1 <= level <= len(_LEVEL_TITLES):
        return _LEVEL_TITLES[level - 1]
    return f"Level {level}"


@dataclass(frozen=True, slots=True)
class LevelStanding:
    """Where a total of experience sits on the ladder."""

    level: int
    title: str
    total_xp: int
    #: Experience needed to be on this level, and to reach the next one.
    floor_xp: int
    next_xp: int

    @property
    def into_level(self) -> int:
        return self.total_xp - self.floor_xp

    @property
    def level_span(self) -> int:
        return max(1, self.next_xp - self.floor_xp)

    @property
    def remaining(self) -> int:
        return max(0, self.next_xp - self.total_xp)

    @property
    def fraction(self) -> float:
        """How far through this level, as a 0-1 ratio for the meter."""
        return min(1.0, max(0.0, self.into_level / self.level_span))

    @property
    def has_started(self) -> bool:
        return self.total_xp > 0


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One award, ready to print: no rule codes, no source keys."""

    day: date
    label: str
    detail: str
    points: int

    @property
    def when(self) -> str:
        return format_relative_date(self.day)

    @property
    def points_display(self) -> str:
        return f"+{self.points} XP"


@dataclass(frozen=True, slots=True)
class RuleTotal:
    """What one rule has paid out so far."""

    rule: XPRule
    points: int


@dataclass(frozen=True, slots=True)
class XPOverview:
    """Everything the progress section renders, read in one pass."""

    standing: LevelStanding
    today_points: int
    week_points: int
    entries: tuple[LedgerEntry, ...] = field(default_factory=tuple)
    milestones: tuple[LevelMilestone, ...] = field(default_factory=tuple)
    rule_totals: tuple[RuleTotal, ...] = field(default_factory=tuple)
    daily: tuple[tuple[date, int], ...] = field(default_factory=tuple)

    @property
    def has_history(self) -> bool:
        return bool(self.entries)

    @property
    def is_empty(self) -> bool:
        return self.standing.total_xp == 0


@dataclass(frozen=True, slots=True)
class SyncResult:
    """What one reconciliation changed. Nothing changed is the normal case."""

    awarded: int = 0
    revalued: int = 0
    revoked: int = 0
    points_added: int = 0
    levels_reached: tuple[int, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return bool(self.awarded or self.revalued or self.revoked)


@dataclass(frozen=True, slots=True)
class PlannedAward:
    """An award the rules say should exist, before storage is consulted."""

    rule: str
    points: int
    detail: str
    day: date
    source_key: str
    activity_id: int | None = None


class XPService:
    """Works out what experience the records have earned, and keeps it stored."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------- the rules

    def expected_awards(self, activities: Iterable[Activity]) -> list[PlannedAward]:
        """Every award the rule book grants for a set of sessions.

        Order matters here and nowhere else: the daily cap is applied as the
        day is walked through, oldest session first, so which session stops
        earning is settled by when it happened rather than by when it was
        typed in.
        """
        ordered = sorted(
            activities,
            key=lambda item: (item.occurred_on, item.id or 0),
        )
        awards: list[PlannedAward] = []
        spent_per_day: dict[date, int] = {}
        first_of_type: dict[str, int] = {}

        for activity in ordered:
            if activity.id is None:
                continue
            first_of_type.setdefault(activity.activity_type, activity.id)

        for activity in ordered:
            if activity.id is None:
                continue
            key = f"activity:{activity.id}"
            day = activity.occurred_on

            if first_of_type.get(activity.activity_type) == activity.id:
                awards.append(
                    PlannedAward(
                        rule=NEW_ACTIVITY_TYPE,
                        points=NEW_TYPE_POINTS,
                        detail=activity.title,
                        day=day,
                        source_key=key,
                        activity_id=activity.id,
                    )
                )

            room = DAILY_SESSION_CAP - spent_per_day.get(day, 0)
            if room <= 0:
                continue
            for rule, points in self._session_points(activity):
                if room <= 0:
                    break
                granted = min(points, room)
                room -= granted
                spent_per_day[day] = spent_per_day.get(day, 0) + granted
                awards.append(
                    PlannedAward(
                        rule=rule,
                        points=granted,
                        detail=activity.title,
                        day=day,
                        source_key=key,
                        activity_id=activity.id,
                    )
                )

        awards.extend(self._week_awards(ordered))
        return awards

    def _session_points(self, activity: Activity) -> list[tuple[str, int]]:
        """What one session earns, rule by rule, before the daily cap.

        Trying a kind of activity for the first time is not in here: that
        award is granted outside the cap, because it can only ever happen once
        per kind and it rewards trying something, not doing more of it.
        """
        points: list[tuple[str, int]] = [(SESSION_RECORDED, SESSION_POINTS)]
        length = min(activity.duration_minutes // MINUTES_PER_POINT, MAX_LENGTH_POINTS)
        if length > 0:
            points.append((SESSION_LENGTH, length))
        if activity.workout_id is not None:
            points.append((PLANNED_SESSION, PLANNED_POINTS))
        return points

    def _week_awards(self, ordered: list[Activity]) -> list[PlannedAward]:
        """One award per week that carried movement on three separate days."""
        days_per_week: dict[tuple[int, int], set[date]] = {}
        for activity in ordered:
            iso = activity.occurred_on.isocalendar()
            days_per_week.setdefault((iso.year, iso.week), set()).add(activity.occurred_on)

        awards: list[PlannedAward] = []
        for (year, week), days in sorted(days_per_week.items()):
            if len(days) < CONSISTENT_WEEK_DAYS:
                continue
            qualifying_day = sorted(days)[CONSISTENT_WEEK_DAYS - 1]
            awards.append(
                PlannedAward(
                    rule=CONSISTENT_WEEK,
                    points=CONSISTENT_WEEK_POINTS,
                    detail=f"{len(days)} active days in week {week}",
                    day=qualifying_day,
                    source_key=f"week:{year}-W{week:02d}",
                )
            )
        return awards

    # ------------------------------------------------------- reconciliation

    def sync(self) -> SyncResult:
        """Bring the ledger into line with the records, and return what moved.

        Safe to call as often as a page is opened: with nothing changed it
        writes nothing and reports nothing. It only touches the awards this
        service owns, so an achievement's points are never swept up in it.
        """
        expected = {
            (award.source_key, award.rule): award
            for award in self.expected_awards(self._data.activities.list_filtered())
        }
        stored = self._data.xp.awarded_rules_by_source()

        awarded = revalued = revoked = points_added = 0

        for (source_key, rule), award in expected.items():
            held = stored.get(source_key, {}).get(rule)
            if held is None:
                if self._write(award) is not None:
                    awarded += 1
                    points_added += award.points
                continue
            if held != (award.points, award.detail):
                self._data.xp.revoke(rule, source_key)
                self._write(award)
                revalued += 1
                points_added += award.points - held[0]

        for source_key, rules in stored.items():
            if not source_key.startswith(_MANAGED_PREFIXES):
                continue
            for rule, (points, _detail) in rules.items():
                if (source_key, rule) in expected:
                    continue
                if self._data.xp.revoke(rule, source_key):
                    revoked += 1
                    points_added -= points

        reached = self.record_levels()
        result = SyncResult(
            awarded=awarded,
            revalued=revalued,
            revoked=revoked,
            points_added=points_added,
            levels_reached=reached,
        )
        if result.changed:
            logger.info(
                "XP ledger synced: %s awarded, %s re-valued, %s revoked",
                awarded,
                revalued,
                revoked,
            )
        return result

    def _write(self, award: PlannedAward) -> XPEvent | None:
        return self._data.xp.award(
            XPEvent(
                occurred_on=award.day,
                rule=award.rule,
                points=award.points,
                detail=award.detail,
                source_key=award.source_key,
                activity_id=award.activity_id,
            )
        )

    def record_levels(self) -> tuple[int, ...]:
        """Date every level the ledger says has been reached, once each.

        Public because experience can arrive from outside this service - an
        unlocked achievement, a finished quest - and that can cross a level
        too. Returns only the levels this call wrote down.

        Walking the ledger in order is what makes the date honest: a level
        reached three weeks ago is recorded against the day the total crossed
        the mark, not against the day the ledger happened to be reconciled.
        """
        running = 0
        reached: list[int] = []
        level = 1
        for event in self._data.xp.list_all():
            running += event.points
            while xp_for_level(level + 1) <= running:
                level += 1
                milestone = self._data.levels.record(
                    LevelMilestone(
                        level=level,
                        reached_on=event.occurred_on,
                        total_xp=running,
                    )
                )
                if milestone is not None:
                    reached.append(level)
        return tuple(reached)

    # ---------------------------------------------------------------- awards

    def award_once(
        self,
        *,
        rule: str,
        points: int,
        detail: str,
        source_key: str,
        day: date,
    ) -> XPEvent | None:
        """Grant a one-off award, or nothing if it was already granted.

        This is how the parts of Pulse that are not sessions - an unlocked
        achievement, a finished quest - put points on the ledger. Their source
        keys are theirs, so :meth:`sync` leaves them alone.
        """
        if source_key.startswith(_MANAGED_PREFIXES):
            raise ValueError(f"{source_key!r} is reconciled from the records, not awarded")
        return self._data.xp.award(
            XPEvent(
                occurred_on=day,
                rule=rule,
                points=points,
                detail=detail,
                source_key=source_key,
            )
        )

    # ----------------------------------------------------------------- reads

    def total_xp(self) -> int:
        return self._data.xp.total()

    def standing(self) -> LevelStanding:
        """The level the stored experience adds up to."""
        total = self.total_xp()
        level = level_for_xp(total)
        return LevelStanding(
            level=level,
            title=level_title(level),
            total_xp=total,
            floor_xp=xp_for_level(level),
            next_xp=xp_for_level(level + 1),
        )

    def overview(self, *, today: date, week_start: int = 0) -> XPOverview:
        """Read the whole progress section. This writes nothing."""
        start, end = week_bounds(today, week_start=week_start)
        history_start = date.fromordinal(today.toordinal() - (HISTORY_DAYS - 1))
        daily = self._data.xp.daily_totals(history_start, today)
        return XPOverview(
            standing=self.standing(),
            today_points=self._data.xp.total_on(today),
            week_points=self._data.xp.total_between(start, end),
            entries=tuple(
                self._entry(event) for event in self._data.xp.list_recent(HISTORY_ENTRIES)
            ),
            milestones=tuple(self._data.levels.list_all()),
            rule_totals=self._rule_totals(),
            daily=tuple(
                (day, daily.get(day, 0))
                for day in (
                    date.fromordinal(history_start.toordinal() + offset)
                    for offset in range(HISTORY_DAYS)
                )
            ),
        )

    def _entry(self, event: XPEvent) -> LedgerEntry:
        rule = rule_for(event.rule)
        return LedgerEntry(
            day=event.occurred_on,
            label=rule.label if rule is not None else event.rule.replace("_", " ").capitalize(),
            detail=event.detail,
            points=event.points,
        )

    def _rule_totals(self) -> tuple[RuleTotal, ...]:
        earned = self._data.xp.rule_totals()
        return tuple(
            RuleTotal(rule=rule, points=earned.get(rule.code, 0))
            for rule in XP_RULES
        )
