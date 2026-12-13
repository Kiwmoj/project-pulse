"""The Recovery Center: what the student says about their own day.

This module is deliberately small, and three things it does *not* do matter
more than anything it does.

**It does not diagnose.** Nothing here names a condition, and nothing here
reads a rating as a symptom. Where soreness is high the wording points at a
person who can look at it, not at an explanation.

**It does not score.** There is no combined readiness index, no recovery
percentage and no traffic light. Four self-reports averaged into one number
would look medical and mean nothing, so the four are shown as they were
given: the student's own ratings, in their own words.

**It does not instruct.** Every suggestion that comes out of a check-in is
optional and says so, rest is always named as a good answer, and nothing in
here ever tells a student to push through anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import format_relative_date, today as today_date
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import CheckIn

logger = get_logger(__name__)

#: How far back the history looks.
HISTORY_DAYS: Final[int] = 14

#: The four things a student can rate, with the words for each step.
ENERGY: Final[str] = "energy"
SLEEP: Final[str] = "sleep_quality"
READINESS: Final[str] = "readiness"
SORENESS: Final[str] = "soreness"


@dataclass(frozen=True, slots=True)
class Scale:
    """One question, its words, and which end of it is worth noticing."""

    field: str
    label: str
    question: str
    words: tuple[str, str, str, str, str]
    #: True when a *high* rating is the one worth a gentler suggestion.
    high_is_heavy: bool = False

    def word_for(self, value: int | None) -> str:
        if value is None:
            return "Not said"
        return self.words[max(1, min(5, value)) - 1]


SCALES: Final[tuple[Scale, ...]] = (
    Scale(
        ENERGY,
        "Energy",
        "How much have you got in the tank today?",
        ("Empty", "Low", "Middling", "Good", "Full"),
    ),
    Scale(
        SLEEP,
        "Sleep",
        "How did you sleep?",
        ("Badly", "Broken", "Alright", "Well", "Very well"),
    ),
    Scale(
        READINESS,
        "Ready to move",
        "How ready do you feel for something physical?",
        ("Not at all", "Not really", "Could do", "Ready", "Raring"),
    ),
    Scale(
        SORENESS,
        "Soreness",
        "How sore are you from what you have already done?",
        ("None", "A little", "Noticeable", "Sore", "Very sore"),
    ),
)
_BY_FIELD: Final[dict[str, Scale]] = {scale.field: scale for scale in SCALES}

#: A rating at or below this is the low end of a scale.
LOW: Final[int] = 2
#: A rating at or above this is the high end.
HIGH: Final[int] = 4

#: Said once, wherever a suggestion appears.
NOT_MEDICAL: Final[str] = (
    "These are your own ratings, not a medical assessment. Pulse cannot tell "
    "you what is wrong, and does not try."
)
#: Said whenever soreness is high.
SEE_SOMEONE: Final[str] = (
    "If something hurts in a way that is not ordinary soreness, talk to "
    "someone who can look at it rather than to an application."
)


def scale_for(field: str) -> Scale | None:
    return _BY_FIELD.get(field)


# ------------------------------------------------------------ view models


@dataclass(frozen=True, slots=True)
class Answer:
    """One rating, as the student gave it."""

    scale: Scale
    value: int | None

    @property
    def label(self) -> str:
        return self.scale.label

    @property
    def word(self) -> str:
        return self.scale.word_for(self.value)

    @property
    def display(self) -> str:
        return "Not said" if self.value is None else f"{self.word} ({self.value} of 5)"

    @property
    def fraction(self) -> float:
        return 0.0 if self.value is None else self.value / 5


@dataclass(frozen=True, slots=True)
class Suggestion:
    """One optional suggestion, and the answer it came from."""

    text: str
    because: str


@dataclass(frozen=True, slots=True)
class DayCheckIn:
    """One day's check-in, ready to print."""

    day: date
    entry: CheckIn | None = None

    @property
    def exists(self) -> bool:
        return self.entry is not None and not self.entry.is_empty

    @property
    def answers(self) -> tuple[Answer, ...]:
        entry = self.entry
        return tuple(
            Answer(scale, getattr(entry, scale.field) if entry else None)
            for scale in SCALES
        )

    @property
    def notes(self) -> str | None:
        return (self.entry.notes if self.entry else None) or None

    @property
    def when_label(self) -> str:
        return format_relative_date(self.day)

    @property
    def summary(self) -> str:
        """What was said, in words, with nothing added up."""
        if not self.exists:
            return "Nothing said about this day"
        said = [
            f"{answer.label.lower()} {answer.word.lower()}"
            for answer in self.answers
            if answer.value is not None
        ]
        return ", ".join(said) if said else "Only a note"


@dataclass(frozen=True, slots=True)
class RecoveryOverview:
    """Everything the Recovery page prints, read in one pass."""

    today: DayCheckIn
    history: tuple[DayCheckIn, ...] = ()
    suggestions: tuple[Suggestion, ...] = ()
    trend: tuple[tuple[date, int], ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.today.exists and not self.history

    @property
    def days_recorded(self) -> int:
        return sum(1 for day in self.history if day.exists)


class RecoveryService:
    """Writes the daily check-in, and reads it back without interpreting it."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ---------------------------------------------------------------- writes

    def save(self, entry: CheckIn) -> CheckIn:
        """Write one day's answers. Saving a day replaces that day's answers."""
        saved = self._data.checkins.save(entry)
        logger.info("Check-in saved for %s (%s answered)", entry.entry_date, entry.answered)
        return saved

    def delete_for(self, day: date) -> bool:
        existing = self._data.checkins.get_for_date(day)
        if existing is None or existing.id is None:
            return False
        return self._data.checkins.delete(existing.id)

    # ----------------------------------------------------------------- reads

    def for_day(self, day: date | None = None) -> DayCheckIn:
        when = day or today_date()
        return DayCheckIn(day=when, entry=self._data.checkins.get_for_date(when))

    def history(self, *, days: int = HISTORY_DAYS, today: date | None = None):
        end = today or today_date()
        start = end - timedelta(days=days - 1)
        stored = {
            entry.entry_date: entry for entry in self._data.checkins.list_between(start, end)
        }
        return tuple(
            DayCheckIn(day=day, entry=stored.get(day))
            for day in (end - timedelta(days=offset) for offset in range(days))
            if day in stored
        )

    def trend(self, *, field: str = ENERGY, days: int = HISTORY_DAYS, today: date | None = None):
        """``(day, rating)`` for one scale, with the unanswered days at zero."""
        end = today or today_date()
        start = end - timedelta(days=days - 1)
        stored = {
            entry.entry_date: getattr(entry, field)
            for entry in self._data.checkins.list_between(start, end)
        }
        return tuple(
            (start + timedelta(days=offset), stored.get(start + timedelta(days=offset)) or 0)
            for offset in range(days)
        )

    def overview(self, *, today: date | None = None) -> RecoveryOverview:
        day = today or today_date()
        current = self.for_day(day)
        return RecoveryOverview(
            today=current,
            history=self.history(today=day),
            suggestions=self.suggestions(day=day),
            trend=self.trend(today=day),
        )

    # ------------------------------------------------------- what it suggests

    def suggestions(self, *, day: date | None = None) -> tuple[Suggestion, ...]:
        """Optional suggestions, each naming the answer it came from.

        Nothing here is produced unless the student said something, and
        nothing here tells anybody to push through anything.
        """
        entry = self._data.checkins.get_for_date(day or today_date())
        if entry is None or entry.is_empty:
            return ()

        out: list[Suggestion] = []
        if entry.soreness is not None and entry.soreness >= HIGH:
            out.append(
                Suggestion(
                    "Something easy, or a rest day. Both are reasonable answers "
                    f"to being this sore. {SEE_SOMEONE}",
                    f"you rated soreness {entry.soreness} of 5",
                )
            )
        if entry.energy is not None and entry.energy <= LOW:
            out.append(
                Suggestion(
                    "A shorter session than usual, or none at all. A day off "
                    "costs you nothing here - no streak, no points lost.",
                    f"you rated energy {entry.energy} of 5",
                )
            )
        if entry.sleep_quality is not None and entry.sleep_quality <= LOW:
            out.append(
                Suggestion(
                    "Keep today gentle and go to bed early if you can. Pulse "
                    "will never suggest trading sleep for training.",
                    f"you rated sleep {entry.sleep_quality} of 5",
                )
            )
        if (
            entry.readiness is not None
            and entry.readiness >= HIGH
            and (entry.soreness or 1) < HIGH
        ):
            out.append(
                Suggestion(
                    "You said you feel ready, so whatever you had in mind "
                    "sounds reasonable. Feeling ready is not a reason to do "
                    "more than you planned.",
                    f"you rated how ready you feel {entry.readiness} of 5",
                )
            )
        return tuple(out)

    def lighter_day_wanted(self, *, day: date | None = None) -> bool:
        """True when today's own answers point at taking it easy.

        Used by the week engine so a suggestion can say "because you said your
        energy was low", rather than appearing from nowhere.
        """
        entry = self._data.checkins.get_for_date(day or today_date())
        if entry is None:
            return False
        return bool(
            (entry.soreness or 0) >= HIGH
            or (entry.energy or 5) <= LOW
            or (entry.sleep_quality or 5) <= LOW
        )
