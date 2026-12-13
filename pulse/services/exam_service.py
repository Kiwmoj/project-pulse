"""Exam Week: what is coming, how heavy the days are, and nothing more.

Three rules hold here.

**Pulse never rearranges a week.** This module reads the timetable, the
assessments and the records; it has no method that moves, shortens or deletes
anything the student wrote down. The heaviest day it can find is still only
described.

**Workload is counted from real entries.** A day's weight is the minutes
actually in the timetable plus the examinations actually due that day. There
is no stress score, no readiness index and no number that cannot be traced to
rows the student entered.

**Revision progress is the student's own target.** ``revision_target_minutes``
is what they said they wanted to put in; the progress against it is focus time
recorded under that subject. When no target is set, the time is still shown
and no target is invented to compare it with.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import (
    format_duration,
    format_relative_date,
    format_short_date,
    today as today_date,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import Assessment, FocusSession, SchoolScheduleEntry

logger = get_logger(__name__)

#: How far ahead the overview looks.
HORIZON_DAYS: Final[int] = 21
#: How many days of workload the week view lays out.
WORKLOAD_DAYS: Final[int] = 14
#: Timetabled minutes in one day before Pulse calls it a heavy day.
BUSY_MINUTES: Final[int] = 360
#: Assessments due on one day before it counts as heavy whatever the clock says.
BUSY_ASSESSMENTS: Final[int] = 2
#: What a short session looks like on a heavy day. A suggestion, not a rule.
EASY_DAY_MINUTES: Final[int] = 20
#: How far back revision is counted when the assessment was added recently.
REVISION_WINDOW_DAYS: Final[int] = 28

KIND_LABELS: Final[dict[str, str]] = {
    "exam": "Exam",
    "test": "Test",
    "coursework": "Coursework",
    "homework": "Homework",
}
#: ``(label, key)`` for the form.
KIND_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Exam", "exam"),
    ("Test", "test"),
    ("Coursework", "coursework"),
    ("Homework", "homework"),
)
#: The kinds that make a day heavy on their own.
_SITTING_KINDS: Final[frozenset[str]] = frozenset({"exam", "test"})


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind.title())


# ------------------------------------------------------------ view models


@dataclass(frozen=True, slots=True)
class ExamCard:
    """One assessment, with the countdown and the revision behind it."""

    assessment: Assessment
    today: date
    recorded_minutes: int = 0
    #: The first day counted towards :attr:`recorded_minutes`.
    counted_from: date | None = None

    @property
    def id(self) -> int | None:
        return self.assessment.id

    @property
    def title(self) -> str:
        return self.assessment.title

    @property
    def kind_label(self) -> str:
        return kind_label(self.assessment.kind)

    @property
    def days_until(self) -> int:
        return (self.assessment.due_on - self.today).days

    @property
    def is_today(self) -> bool:
        return self.days_until == 0

    @property
    def is_past(self) -> bool:
        return self.days_until < 0

    @property
    def is_done(self) -> bool:
        return self.assessment.is_done

    @property
    def countdown(self) -> str:
        """The countdown in words, never as a bare number."""
        days = self.days_until
        if self.is_done:
            return "Done"
        if days == 0:
            return "Today"
        if days == 1:
            return "Tomorrow"
        if days < 0:
            return f"{abs(days)} days ago"
        if days < 7:
            return f"In {days} days"
        weeks = days // 7
        rest = days % 7
        if rest == 0:
            return f"In {weeks} week" if weeks == 1 else f"In {weeks} weeks"
        return f"In {days} days"

    @property
    def when(self) -> str:
        """The date, and the time of day when one was given."""
        day = format_short_date(self.assessment.due_on)
        slot = self.assessment.time_range
        return f"{day}, {slot}" if slot else day

    @property
    def target_minutes(self) -> int:
        return self.assessment.revision_target_minutes

    @property
    def has_target(self) -> bool:
        return self.assessment.has_target

    @property
    def remaining_minutes(self) -> int:
        return max(0, self.target_minutes - self.recorded_minutes)

    @property
    def fraction(self) -> float:
        if not self.has_target:
            return 0.0
        return min(1.0, self.recorded_minutes / self.target_minutes)

    @property
    def counted_from_label(self) -> str:
        """Where the revision figure starts, so it can be checked."""
        if self.counted_from is None:
            return "counted from your study sessions"
        return f"counted since {format_short_date(self.counted_from)}"

    @property
    def revision_display(self) -> str:
        """What has been studied for this, said honestly either way."""
        recorded = format_duration(self.recorded_minutes) if self.recorded_minutes else "Nothing"
        if not self.assessment.subject:
            return "No subject set, so revision cannot be counted towards it"
        if not self.has_target:
            return f"{recorded} of {self.assessment.subject}, {self.counted_from_label}"
        return (
            f"{recorded} of {format_duration(self.target_minutes)} planned, "
            f"{self.counted_from_label}"
        )

    @property
    def per_day_note(self) -> str | None:
        """What the remaining target works out at, if it is still ahead."""
        if not self.has_target or self.is_past or self.remaining_minutes == 0:
            return None
        days = max(1, self.days_until)
        each = self.remaining_minutes // days
        if each <= 0:
            return None
        return (
            f"{format_duration(self.remaining_minutes)} left of your own target - "
            f"about {format_duration(each)} a day until then. It is your target, "
            "and you can change it."
        )


@dataclass(frozen=True, slots=True)
class WorkloadDay:
    """One day ahead, weighed by what is actually written down for it."""

    day: date
    timetable_minutes: int = 0
    entries: tuple[SchoolScheduleEntry, ...] = ()
    assessments: tuple[Assessment, ...] = ()

    @property
    def assessment_minutes(self) -> int:
        return sum(item.minutes for item in self.assessments)

    @property
    def total_minutes(self) -> int:
        return self.timetable_minutes + self.assessment_minutes

    @property
    def sittings(self) -> tuple[Assessment, ...]:
        return tuple(item for item in self.assessments if item.kind in _SITTING_KINDS)

    @property
    def is_busy(self) -> bool:
        return (
            self.total_minutes >= BUSY_MINUTES
            or bool(self.sittings)
            or len(self.assessments) >= BUSY_ASSESSMENTS
        )

    @property
    def weekday_label(self) -> str:
        return format_relative_date(self.day)

    @property
    def reason(self) -> str:
        """Why this day looks heavy, in the numbers it was judged on."""
        parts: list[str] = []
        if self.timetable_minutes:
            lessons = len(self.entries)
            word = "entry" if lessons == 1 else "entries"
            parts.append(
                f"{format_duration(self.timetable_minutes)} timetabled "
                f"across {lessons} {word}"
            )
        for item in self.assessments:
            parts.append(f"{kind_label(item.kind).lower()}: {item.title}")
        if not parts:
            return "Nothing written down for this day"
        return "; ".join(parts)

    @property
    def suggestion(self) -> str | None:
        """An optional lighter day. Never an instruction, never automatic."""
        if not self.is_busy:
            return None
        if self.sittings:
            return (
                f"You have an exam written down. {EASY_DAY_MINUTES} minutes of "
                "walking is plenty on a day like this, and resting instead is "
                "a perfectly good answer."
            )
        return (
            f"{format_duration(self.total_minutes)} is a long day. A short "
            f"{EASY_DAY_MINUTES} minute session, or none, both count as "
            "looking after it."
        )


@dataclass(frozen=True, slots=True)
class ExamOverview:
    """Everything the Exams section prints, read in one pass."""

    today: date
    upcoming: tuple[ExamCard, ...] = ()
    past: tuple[ExamCard, ...] = ()
    workload: tuple[WorkloadDay, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.upcoming and not self.past

    @property
    def next_up(self) -> ExamCard | None:
        return self.upcoming[0] if self.upcoming else None

    @property
    def busy_days(self) -> tuple[WorkloadDay, ...]:
        return tuple(day for day in self.workload if day.is_busy)

    @property
    def summary(self) -> str:
        if not self.upcoming:
            return "Nothing coming up"
        count = len(self.upcoming)
        word = "assessment" if count == 1 else "assessments"
        nearest = self.upcoming[0]
        # The title is the student's own words: it is printed as they wrote
        # it, whatever the rest of the sentence does.
        return f"{count} {word} ahead - next is {nearest.title} {nearest.countdown.lower()}"

    @property
    def planned_minutes(self) -> int:
        return sum(card.target_minutes for card in self.upcoming)

    @property
    def recorded_minutes(self) -> int:
        return sum(card.recorded_minutes for card in self.upcoming)


class ExamService:
    """Reads and writes assessments, and weighs the days they fall on."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ---------------------------------------------------------------- writes

    def add(self, assessment: Assessment) -> Assessment:
        return self._data.assessments.add(assessment)

    def update(self, assessment: Assessment) -> Assessment:
        return self._data.assessments.update(assessment)

    def set_done(self, assessment_id: int, done: bool = True) -> Assessment | None:
        """Mark one as sat or handed in. It stays on record either way."""
        return self._data.assessments.set_done(assessment_id, done)

    def delete(self, assessment_id: int) -> bool:
        return self._data.assessments.delete(assessment_id)

    def get(self, assessment_id: int) -> Assessment | None:
        return self._data.assessments.get(assessment_id)

    def subjects(self) -> list[str]:
        """Subjects already used anywhere, so a form can offer them back."""
        known = {subject for subject in self._data.assessments.subjects_seen()}
        known.update(self._data.focus.subjects_seen())
        known.update(
            entry.subject
            for entry in self._data.schedule.list_all()
            if entry.subject
        )
        return sorted(known)

    # ----------------------------------------------------------------- reads

    def next_assessment(self, *, today: date | None = None) -> Assessment | None:
        """The nearest thing still ahead, or None."""
        day = today or today_date()
        ahead = self._data.assessments.list_upcoming(day)
        return ahead[0] if ahead else None

    def upcoming(self, *, today: date | None = None, limit: int | None = None):
        day = today or today_date()
        sessions = self._data.focus.list_between(day - timedelta(days=365), day)
        return tuple(
            self._card(item, day, sessions)
            for item in self._data.assessments.list_upcoming(day, limit=limit)
        )

    def past(self, *, today: date | None = None, limit: int = 6):
        day = today or today_date()
        sessions = self._data.focus.list_between(day - timedelta(days=365), day)
        return tuple(
            self._card(item, day, sessions)
            for item in self._data.assessments.list_past(day, limit=limit)
        )

    def card(self, assessment_id: int, *, today: date | None = None) -> ExamCard | None:
        assessment = self._data.assessments.get(assessment_id)
        if assessment is None:
            return None
        day = today or today_date()
        return self._card(
            assessment, day, self._data.focus.list_between(day - timedelta(days=365), day)
        )

    def _card(
        self, assessment: Assessment, day: date, sessions: list[FocusSession]
    ) -> ExamCard:
        since = _counted_from(assessment, day)
        return ExamCard(
            assessment=assessment,
            today=day,
            recorded_minutes=_revision_minutes(assessment, sessions, since),
            counted_from=since if assessment.subject else None,
        )

    def workload(
        self, *, today: date | None = None, days: int = WORKLOAD_DAYS
    ) -> tuple[WorkloadDay, ...]:
        """The days ahead, each weighed by what is written down for it."""
        start = today or today_date()
        end = start + timedelta(days=days - 1)
        due = self._data.assessments.list_between(start, end)
        week = {
            weekday: self._data.schedule.list_for_day(weekday) for weekday in range(7)
        }
        out: list[WorkloadDay] = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            entries = tuple(week[day.weekday()])
            out.append(
                WorkloadDay(
                    day=day,
                    timetable_minutes=sum(entry.duration_minutes for entry in entries),
                    entries=entries,
                    assessments=tuple(item for item in due if item.due_on == day),
                )
            )
        return tuple(out)

    def day(self, day: date) -> WorkloadDay:
        """One day's weight, for the dashboard and the week engine."""
        return self.workload(today=day, days=1)[0]

    def overview(self, *, today: date | None = None) -> ExamOverview:
        day = today or today_date()
        return ExamOverview(
            today=day,
            upcoming=self.upcoming(today=day),
            past=self.past(today=day),
            workload=self.workload(today=day),
        )


def _revision_minutes(
    assessment: Assessment, sessions: list[FocusSession], since: date
) -> int:
    """Focus recorded under this subject inside the window being counted.

    Matching is on the subject the student typed, ignoring case. A session
    with no subject counts towards nothing, because Pulse cannot know what it
    was for and will not guess.
    """
    subject = (assessment.subject or "").strip().lower()
    if not subject:
        return 0
    seconds = sum(
        session.focus_seconds
        for session in sessions
        if (session.subject or "").strip().lower() == subject
        and since <= session.occurred_on <= assessment.due_on
    )
    return seconds // 60


def _counted_from(assessment: Assessment, today: date) -> date:
    """The first day that counts: when it was written down, or four weeks ago.

    Whichever is earlier, so revision done before the exam was entered is not
    thrown away, and an assessment entered months ago is not credited with a
    whole term of study it had nothing to do with.
    """
    window = today - timedelta(days=REVISION_WINDOW_DAYS)
    added = _added_on(assessment)
    return min(added, window) if added else window


def _added_on(assessment: Assessment) -> date | None:
    stamp = assessment.created_at
    if not stamp:
        return None
    try:
        return date.fromisoformat(stamp[:10])
    except ValueError:  # pragma: no cover - stored values are ISO
        return None
