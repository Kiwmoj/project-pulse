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
from pulse.services.catalog import activity_type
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
        return format_duration(self.minutes)


class RecommendationService:
    """Generates suggested activities from the timetable and the history."""

    def __init__(self, data: DataContext, schedule: ScheduleService | None = None) -> None:
        self._data = data
        self._schedule = schedule or ScheduleService(data)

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

        facts = _Facts.read(self._data, day)
        if not facts.has_anything:
            logger.debug("No suggestions: nothing recorded and no timetable")
            return ()

        candidates: list[Suggestion] = []
        for rule in (
            self._from_free_gap,
            self._after_last_commitment,
            self._recovery_day,
            self._lapsed_history,
            self._behind_last_week,
        ):
            found = rule(day, clock, facts)
            if found is not None:
                candidates.append(found)

        candidates.sort(key=lambda item: item.priority, reverse=True)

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

    # ------------------------------------------------------------------ rules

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
        if facts.minutes_last_week_to_date <= 0:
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

    @property
    def has_anything(self) -> bool:
        return self.has_schedule or self.has_history

    def alternative_type(self, used: set[str]) -> str | None:
        """The best activity type that no suggestion has claimed yet."""
        return next((key for key in self.type_preference if key not in used), None)

    @classmethod
    def read(cls, data: DataContext, day: date) -> "_Facts":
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


def _clamp_session(minutes: int) -> int:
    return max(MIN_SESSION_MINUTES, min(int(minutes), MAX_SESSION_MINUTES))
