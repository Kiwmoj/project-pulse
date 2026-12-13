"""The scheduling engine behind "suggested activities".

Every suggestion is produced by a rule that reads the student's own timetable
and activity history, and every suggestion carries the sentence explaining why
it was made. If the database holds nothing to reason from, the engine returns
nothing - it never pads the dashboard with generic advice dressed up as a
recommendation.

Rules, in the order they are considered:

``free_gap``      a long enough unbooked stretch left in today's timetable
``after_school``  the day's last commitment has an evening after it
``recovery``      today is already well above this student's usual day
``lapsed``        nothing has been recorded for several days
``behind_week``   this week is behind the same point of last week

Phase 5 added the rest of what a student's week actually contains:

``recovery_checkin``  today's check-in says to take it easy - this one is
                      exclusive, because a day the student has called heavy
                      is not a day to offer four more ideas on
``busy_day``          the timetable and what is due make today a heavy one
``before_exam``       something is sat or handed in today or tomorrow
``free_weekend``      a weekend day with nothing timetabled and nothing yet
``study_break``       a long stretch of focus time already recorded today

On a day the timetable has already filled, the rules that push volume -
``lapsed`` and ``behind_week`` - stay quiet. Telling a student who is at
school for six hours that they are behind last week would be true and
useless.

No suggestion is ever placed over a school commitment or an examination
sitting: a window that overlaps one is dropped rather than moved, because
moving it would mean guessing at a day only the student can see.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Final

from pulse.core.datetime_utils import (
    format_duration,
    format_short_date,
    format_time,
    today,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Assessment
from pulse.services.catalog import activity_type
from pulse.services.exam_service import ExamService
from pulse.services.recovery_service import RecoveryService
from pulse.services.schedule_service import ScheduleService

logger = get_logger(__name__)

#: A gap shorter than this leaves no time to change, move and come back.
MIN_GAP_MINUTES: Final[int] = 30
#: Time to leave at either end of a gap.
GAP_BUFFER_MINUTES: Final[int] = 10
#: Nothing longer than this is ever suggested as a single session.
MAX_SESSION_MINUTES: Final[int] = 60
MIN_SESSION_MINUTES: Final[int] = 15
#: Days without a record before the engine mentions it.
LAPSE_DAYS: Final[int] = 3
#: How much of a student's own daily average counts as a heavy day.
HEAVY_DAY_FACTOR: Final[float] = 1.5
#: How far back "what this student usually does" is measured.
HISTORY_DAYS: Final[int] = 28
#: All that is ever suggested on a day the student called heavy.
EASY_MINUTES: Final[int] = 20
#: Focus time in a day before a movement break is worth mentioning.
STUDY_BREAK_MINUTES: Final[int] = 90
#: A free weekend day earns a longer suggestion than a school day.
WEEKEND_MINUTES: Final[int] = 45


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One recommendation, with the reasoning that produced it.

    ``title_template`` is filled in from the activity type rather than being
    a finished string, so that a suggestion which has to be re-targeted onto
    a different type (because another rule already claimed the first choice)
    still reads correctly.
    """

    rule: str
    title_template: str
    activity_type: str
    minutes: int
    #: The sentence shown under the suggestion. Always states real numbers.
    reason: str
    start: time | None = None
    end: time | None = None
    priority: int = 0
    #: False for a suggestion there is nothing to record, such as a rest day.
    actionable: bool = True
    #: True when this suggestion should be the only one shown.
    exclusive: bool = False

    @property
    def title(self) -> str:
        info = activity_type(self.activity_type)
        return self.title_template.format(
            label=info.label, label_lower=info.label.lower(), phrase=info.phrase
        )

    def retargeted(self, activity_type_key: str) -> "Suggestion":
        """The same recommendation aimed at a different activity type."""
        return replace(self, activity_type=activity_type_key)

    @property
    def window_label(self) -> str | None:
        if self.start is None:
            return None
        if self.end is None:
            return f"from {format_time(self.start)}"
        return f"{format_time(self.start)} - {format_time(self.end)}"

    @property
    def duration_label(self) -> str:
        return format_duration(self.minutes) if self.minutes else "Rest"


class RecommendationService:
    """Generates suggested activities from the timetable and the history."""

    def __init__(
        self,
        data: DataContext,
        schedule: ScheduleService | None = None,
        *,
        exams: ExamService | None = None,
        recovery: RecoveryService | None = None,
    ) -> None:
        self._data = data
        self._schedule = schedule or ScheduleService(data)
        self._exams = exams or ExamService(data)
        self._recovery = recovery or RecoveryService(data)

    def suggestions(
        self,
        *,
        reference: date | None = None,
        now: time | None = None,
        limit: int = 3,
    ) -> tuple[Suggestion, ...]:
        """Up to ``limit`` recommendations for ``reference``, best first."""
        day = reference or today()
        clock = now if now is not None else datetime.now().time()

        facts = self._read(day)
        if not facts.has_anything:
            logger.debug("No suggestions: nothing recorded and no timetable")
            return ()

        candidates: list[Suggestion] = []
        for rule in (
            self._rest_after_checkin,
            self._busy_day,
            self._before_an_exam,
            self._from_free_gap,
            self._free_weekend,
            self._after_a_study_block,
            self._after_last_commitment,
            self._recovery_day,
            self._lapsed_history,
            self._behind_last_week,
        ):
            found = rule(day, clock, facts)
            if found is not None and not facts.conflicts(found):
                candidates.append(found)

        candidates.sort(key=lambda item: item.priority, reverse=True)

        if candidates and candidates[0].exclusive:
            # The student has said today is heavy. Offering three more ideas
            # underneath "take it easy" would be arguing with them.
            logger.debug("Only the exclusive suggestion: %s", candidates[0].rule)
            return (candidates[0],)

        chosen: list[Suggestion] = []
        seen_types: set[str] = set()
        for candidate in candidates:
            if candidate.activity_type in seen_types:
                alternative = facts.alternative_type(seen_types)
                if alternative is None:
                    continue
                candidate = candidate.retargeted(alternative)
            seen_types.add(candidate.activity_type)
            chosen.append(candidate)
            if len(chosen) >= max(1, limit):
                break

        logger.debug("Suggestions: %s", [item.rule for item in chosen])
        return tuple(chosen)

    def _read(self, day: date) -> "_Facts":
        """One pass over everything the rules reason from."""
        return _Facts.read(
            self._data,
            day,
            workload=self._exams.day(day),
            next_assessment=self._exams.next_assessment(today=day),
            lighter_day=self._recovery.lighter_day_wanted(day=day),
            checkin_reason=self._checkin_reason(day),
        )

    def _checkin_reason(self, day: date) -> str | None:
        """The student's own answers, named rather than summarised."""
        entry = self._data.checkins.get_for_date(day)
        if entry is None:
            return None
        said = []
        if entry.energy is not None and entry.energy <= 2:
            said.append(f"your energy {entry.energy} of 5")
        if entry.sleep_quality is not None and entry.sleep_quality <= 2:
            said.append(f"your sleep {entry.sleep_quality} of 5")
        if entry.soreness is not None and entry.soreness >= 4:
            said.append(f"your soreness {entry.soreness} of 5")
        if not said:
            return None
        if len(said) == 1:
            return said[0]
        return ", ".join(said[:-1]) + " and " + said[-1]

    # ------------------------------------------------------------------ rules

    def _rest_after_checkin(
        self, day: date, clock: time, facts: "_Facts"
    ) -> Suggestion | None:
        """Today's check-in asked for an easy day, so that is the suggestion."""
        if not facts.lighter_day or facts.checkin_reason is None:
            return None
        return Suggestion(
            rule="recovery_checkin",
            title_template="Rest today, or something very easy",
            activity_type="mobility",
            minutes=0,
            reason=(
                f"Your check-in today put {facts.checkin_reason}. A day off "
                "costs you nothing here - there is no streak to break."
            ),
            priority=130,
            actionable=False,
            exclusive=True,
        )

    def _busy_day(self, day: date, clock: time, facts: "_Facts") -> Suggestion | None:
        """A heavy day earns a short walk, and nothing more."""
        if not facts.busy_today or facts.busy_reason is None:
            return None
        if facts.minutes_today >= EASY_MINUTES:
            return None
        return Suggestion(
            rule="busy_day",
            title_template="A short walk, if you want one",
            activity_type="walk",
            minutes=EASY_MINUTES,
            reason=(
                f"Today is a heavy one: {facts.busy_reason}. "
                f"{EASY_MINUTES} minutes is plenty, and resting instead is a "
                "perfectly good answer."
            ),
            priority=110,
        )

    def _before_an_exam(
        self, day: date, clock: time, facts: "_Facts"
    ) -> Suggestion | None:
        """Something is sat or handed in within a day: keep it short and early."""
        assessment = facts.next_assessment
        if assessment is None or facts.busy_today:
            # A heavy day already says the same thing, and names the exam
            # while saying it.
            return None
        days_away = (assessment.due_on - day).days
        if days_away < 0 or days_away > 1:
            return None
        when = "today" if days_away == 0 else "tomorrow"
        start = facts.sitting_end_today if days_away == 0 else None
        return Suggestion(
            rule="before_exam",
            title_template="Twenty minutes outside",
            activity_type="walk",
            minutes=EASY_MINUTES,
            reason=(
                f"{assessment.title} is {when}. Something short and easy, or "
                "nothing at all - this is not the week to add to the load."
            ),
            start=start,
            priority=105,
        )

    def _free_weekend(
        self, day: date, clock: time, facts: "_Facts"
    ) -> Suggestion | None:
        """A weekend day with nothing on it is the one worth a longer idea."""
        if day.weekday() < 5 or facts.has_commitments_today:
            return None
        if facts.minutes_today > 0 or facts.busy_today:
            return None
        return Suggestion(
            rule="free_weekend",
            title_template="{label} while the day is free",
            activity_type=facts.preferred_type,
            minutes=_clamp_session(max(facts.typical_session_minutes, WEEKEND_MINUTES)),
            reason=(
                f"It is {day.strftime('%A')} and you have nothing timetabled "
                "and nothing recorded yet. A good day for something you enjoy."
            ),
            priority=90,
        )

    def _after_a_study_block(
        self, day: date, clock: time, facts: "_Facts"
    ) -> Suggestion | None:
        """A long stretch of focus time is worth standing up after."""
        if facts.study_minutes_today < STUDY_BREAK_MINUTES:
            return None
        if facts.minutes_today > 0:
            return None
        return Suggestion(
            rule="study_break",
            title_template="Get up and move for a bit",
            activity_type="study_break",
            minutes=15,
            reason=(
                f"You have recorded {format_duration(facts.study_minutes_today)} "
                "of focus time today."
            ),
            priority=85,
        )

    def _from_free_gap(self, day: date, clock: time, facts: "_Facts") -> Suggestion | None:
        """Fill a gap that is genuinely free in today's timetable."""
        gaps = self._schedule.free_gaps(
            day.weekday(), after=clock, minimum_minutes=MIN_GAP_MINUTES
        )
        if not gaps:
            return None

        gap = gaps[0]
        minutes = _clamp_session(gap.minutes - GAP_BUFFER_MINUTES)
        if minutes < MIN_SESSION_MINUTES:
            return None

        return Suggestion(
            rule="free_gap",
            title_template="{label} in your free period",
            activity_type=facts.preferred_type,
            minutes=minutes,
            reason=(
                f"You have {format_duration(gap.minutes)} free "
                f"{gap.describe()} today."
            ),
            start=gap.start,
            end=gap.end,
            priority=100,
        )

    def _after_last_commitment(
        self, day: date, clock: time, facts: "_Facts"
    ) -> Suggestion | None:
        """Suggest something once the timetable is done for the day."""
        entries = self._schedule.entries_for_day(day.weekday())
        if not entries:
            return None
        last = max(entries, key=lambda entry: entry.end_minute)
        if last.end_time <= clock:
            return None
        sitting = facts.sitting_end_today
        if sitting is not None and sitting > last.end_time:
            # An examination is a commitment too, even though it is not part
            # of a normal week.
            return Suggestion(
                rule="after_school",
                title_template="{label} once you are finished",
                activity_type=facts.preferred_type,
                minutes=_clamp_session(facts.typical_session_minutes or 30),
                reason=(
                    f"Your last commitment today finishes at {format_time(sitting)}."
                ),
                start=sitting,
                priority=60,
            )

        return Suggestion(
            rule="after_school",
            title_template="{label} after " + last.title.replace("{", "").replace("}", ""),
            activity_type=facts.preferred_type,
            minutes=_clamp_session(facts.typical_session_minutes or 30),
            reason=(
                f"{last.title} is your last commitment today and finishes at "
                f"{format_time(last.end_time)}."
            ),
            start=last.end_time,
            priority=60,
        )

    def _recovery_day(self, day: date, clock: time, facts: "_Facts") -> Suggestion | None:
        """A heavy day earns mobility work rather than more of the same."""
        if facts.average_daily_minutes <= 0 or facts.minutes_today <= 0:
            return None
        if facts.minutes_today < facts.average_daily_minutes * HEAVY_DAY_FACTOR:
            return None
        return Suggestion(
            rule="recovery",
            title_template="Mobility and stretching",
            activity_type="mobility",
            minutes=20,
            reason=(
                f"You have already recorded {format_duration(facts.minutes_today)} today, "
                f"against a daily average of {format_duration(facts.average_daily_minutes)} "
                f"over the last {HISTORY_DAYS} days."
            ),
            priority=80,
        )

    def _lapsed_history(self, day: date, clock: time, facts: "_Facts") -> Suggestion | None:
        """Nothing recorded for a while, and the engine says exactly how long."""
        if facts.last_active is None or facts.days_since_active < LAPSE_DAYS:
            return None
        if facts.busy_today:
            # Not on a day the student's own timetable has already filled.
            return None
        return Suggestion(
            rule="lapsed",
            title_template="Get back to {phrase}",
            activity_type=facts.preferred_type,
            minutes=_clamp_session(facts.typical_session_minutes or 25),
            reason=(
                f"Your last recorded activity was {facts.days_since_active} days ago, "
                f"on {format_short_date(facts.last_active)}."
            ),
            priority=70,
        )

    def _behind_last_week(self, day: date, clock: time, facts: "_Facts") -> Suggestion | None:
        """Compare like with like: this week so far against last week's same stretch."""
        if facts.minutes_last_week_to_date <= 0 or facts.busy_today:
            return None
        if facts.minutes_this_week >= facts.minutes_last_week_to_date:
            return None
        shortfall = facts.minutes_last_week_to_date - facts.minutes_this_week
        return Suggestion(
            rule="behind_week",
            title_template="Short {label_lower} to level up this week",
            activity_type=facts.preferred_type,
            minutes=_clamp_session(max(MIN_SESSION_MINUTES, min(shortfall, 45))),
            reason=(
                f"You are {format_duration(shortfall)} behind where you were by this "
                f"day last week ({format_duration(facts.minutes_this_week)} against "
                f"{format_duration(facts.minutes_last_week_to_date)})."
            ),
            priority=40,
        )


# ----------------------------------------------------------------------- facts


@dataclass(frozen=True, slots=True)
class _Facts:
    """One read of everything the rules need, so each rule stays cheap."""

    minutes_today: int
    minutes_this_week: int
    minutes_last_week_to_date: int
    average_daily_minutes: int
    typical_session_minutes: int
    preferred_type: str
    #: Types ranked by how much this student actually does them, with sensible
    #: defaults appended so a second suggestion still has somewhere to go.
    type_preference: tuple[str, ...]
    last_active: date | None
    days_since_active: int
    has_schedule: bool
    has_history: bool
    #: What school and what is due make of today.
    busy_today: bool = False
    busy_reason: str | None = None
    has_commitments_today: bool = False
    #: When the last examination sitting of today ends, if there is one.
    sitting_end_today: time | None = None
    #: The nearest assessment still ahead, or None.
    next_assessment: Assessment | None = None
    #: Focus minutes recorded today.
    study_minutes_today: int = 0
    #: Today's check-in asked for an easier day.
    lighter_day: bool = False
    #: The answers behind that, named.
    checkin_reason: str | None = None
    #: The busy windows of today: school, then anything being sat.
    busy_windows: tuple[tuple[time, time], ...] = ()

    @property
    def has_anything(self) -> bool:
        return self.has_schedule or self.has_history or self.next_assessment is not None

    def conflicts(self, suggestion: Suggestion) -> bool:
        """True when a suggestion would sit on top of a school commitment."""
        start = suggestion.start
        if start is None:
            return False
        finish = suggestion.end or _plus_minutes(start, suggestion.minutes)
        return any(
            start < window_end and finish > window_start
            for window_start, window_end in self.busy_windows
        )

    def alternative_type(self, used: set[str]) -> str | None:
        """The best activity type that no suggestion has claimed yet."""
        return next((key for key in self.type_preference if key not in used), None)

    @classmethod
    def read(
        cls,
        data: DataContext,
        day: date,
        *,
        workload=None,
        next_assessment: Assessment | None = None,
        lighter_day: bool = False,
        checkin_reason: str | None = None,
    ) -> "_Facts":
        activities = data.activities

        history_start = day - timedelta(days=HISTORY_DAYS - 1)
        window = activities.list_between(history_start, day)
        minutes_by_type = activities.minutes_by_type(history_start, day)

        week_start, _week_end = week_bounds(day, week_start=0)
        last_week_start = week_start - timedelta(days=7)
        last_week_same_point = last_week_start + (day - week_start)

        durations = [item.duration_minutes for item in window if item.duration_minutes > 0]
        total_window = sum(durations)
        last_active = activities.last_activity_date()
        ranked = _rank_types(minutes_by_type)

        entries = data.schedule.list_for_day(day.weekday())
        sittings = [
            item
            for item in data.assessments.list_for_day(day)
            if item.start_time is not None and item.end_time is not None
        ]
        windows = [(entry.start_time, entry.end_time) for entry in entries]
        windows.extend(
            (item.start_time, item.end_time)
            for item in sittings
            if item.start_time is not None and item.end_time is not None
        )

        return cls(
            minutes_today=activities.total_minutes_between(day, day),
            minutes_this_week=activities.total_minutes_between(week_start, day),
            minutes_last_week_to_date=activities.total_minutes_between(
                last_week_start, last_week_same_point
            ),
            average_daily_minutes=round(total_window / HISTORY_DAYS) if total_window else 0,
            typical_session_minutes=round(sum(durations) / len(durations)) if durations else 0,
            preferred_type=ranked[0],
            type_preference=ranked,
            last_active=last_active,
            days_since_active=(day - last_active).days if last_active else 0,
            has_schedule=data.schedule.count() > 0,
            has_history=activities.count() > 0,
            busy_today=bool(workload and workload.is_busy),
            busy_reason=workload.reason if workload and workload.is_busy else None,
            has_commitments_today=bool(entries) or bool(sittings),
            sitting_end_today=max(
                (item.end_time for item in sittings if item.end_time is not None),
                default=None,
            ),
            next_assessment=next_assessment,
            study_minutes_today=round(data.focus.seconds_on(day) / 60),
            lighter_day=lighter_day,
            checkin_reason=checkin_reason,
            busy_windows=tuple(windows),
        )


#: Fallbacks appended to a student's own habits, so a second or third
#: suggestion always has an unused type available.
_DEFAULT_TYPE_ORDER: Final[tuple[str, ...]] = (
    "walk",
    "mobility",
    "run",
    "strength",
    "cycle",
    "sport",
    "study_break",
)


def _rank_types(minutes_by_type: dict[str, int]) -> tuple[str, ...]:
    """The student's types by recorded minutes, then the standard fallbacks."""
    ranked = [
        key
        for key, _minutes in sorted(
            minutes_by_type.items(), key=lambda pair: pair[1], reverse=True
        )
    ]
    ranked.extend(key for key in _DEFAULT_TYPE_ORDER if key not in ranked)
    return tuple(ranked)


def _plus_minutes(start: time, minutes: int) -> time:
    """``start`` plus ``minutes``, stopping at the end of the day."""
    total = start.hour * 60 + start.minute + max(0, minutes)
    if total >= 24 * 60:
        return time(23, 59)
    return time(total // 60, total % 60)


def _clamp_session(minutes: int) -> int:
    return max(MIN_SESSION_MINUTES, min(int(minutes), MAX_SESSION_MINUTES))
