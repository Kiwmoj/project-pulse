"""Study Mode: a focus timer that records what actually happened.

Three decisions shape this module.

**The clock is written down as it runs.** A session's row exists from the
moment it starts and its seconds are saved every few ticks, so a session that
Pulse never saw end - the application was quit, the machine slept - is still
on record for the time it did run. The next start-up closes it as
``interrupted`` rather than deleting it or quietly rounding it up to the full
planned length.

**Focus is counted, not estimated.** ``focus_seconds`` is time the clock was
actually running: paused time is not focus, and break time is kept separately
so neither can inflate the other. Minutes are rounded down.

**Study earns no experience.** There is no XP for studying and no streak for
studying every day. A system that paid for hours at a desk would pay most to
the student who slept least, which is exactly the behaviour this application
is supposed not to encourage. Study Mode reports; it does not score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final

from pulse.core.datetime_utils import (
    format_duration,
    format_short_date,
    format_time,
    iso_now,
    today as today_date,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import FocusSession, SchoolScheduleEntry

logger = get_logger(__name__)

#: What the timer offers, in minutes. The student may type any length.
DURATION_CHOICES: Final[tuple[tuple[str, int], ...]] = (
    ("15 min", 15),
    ("25 min", 25),
    ("40 min", 40),
    ("50 min", 50),
)
BREAK_CHOICES: Final[tuple[tuple[str, int], ...]] = (
    ("No break", 0),
    ("5 min", 5),
    ("10 min", 10),
)
DEFAULT_FOCUS_MINUTES: Final[int] = 25
DEFAULT_BREAK_MINUTES: Final[int] = 5
#: Longest session the timer will set. Longer than this is not focus.
MAX_FOCUS_MINUTES: Final[int] = 120
MIN_FOCUS_MINUTES: Final[int] = 5

#: How much studying in one day before a movement break is worth mentioning.
BREAK_AFTER_MINUTES: Final[int] = 50
#: How long that break is suggested for.
BREAK_WALK_MINUTES: Final[int] = 10
#: How many days the study history looks back over.
HISTORY_DAYS: Final[int] = 14
HISTORY_SESSIONS: Final[int] = 12

#: Statuses, as the database stores them.
RUNNING: Final[str] = "running"
FINISHED: Final[str] = "finished"
STOPPED: Final[str] = "stopped"
INTERRUPTED: Final[str] = "interrupted"

_STATUS_WORDS: Final[dict[str, str]] = {
    FINISHED: "Finished",
    STOPPED: "Stopped early",
    INTERRUPTED: "Pulse closed while it ran",
    RUNNING: "Running",
}


def describe_status(status: str) -> str:
    """The status in words a student would use, not the stored token."""
    return _STATUS_WORDS.get(status, status)


# ------------------------------------------------------------ view models


@dataclass(frozen=True, slots=True)
class FocusEntry:
    """One past session, ready to print."""

    session: FocusSession

    @property
    def id(self) -> int | None:
        return self.session.id

    @property
    def title(self) -> str:
        return self.session.subject or "Study"

    @property
    def minutes(self) -> int:
        return self.session.focus_minutes

    @property
    def duration_label(self) -> str:
        if self.session.focus_seconds < 60:
            seconds = self.session.focus_seconds
            return f"{seconds} sec" if seconds else "No time recorded"
        return format_duration(self.session.focus_minutes)

    @property
    def when_label(self) -> str:
        started = _parse(self.session.started_at)
        when = format_short_date(self.session.occurred_on)
        if started is None:  # pragma: no cover - stored values are ISO
            return when
        return f"{when} at {format_time(started.time())}"

    @property
    def status_label(self) -> str:
        return describe_status(self.session.status)

    @property
    def meta(self) -> str:
        """One line that says what happened, including what did not."""
        planned = format_duration(self.session.planned_minutes)
        parts = [f"{self.when_label} - {self.duration_label} of {planned} planned"]
        if self.session.break_seconds >= 60:
            parts.append(f"{format_duration(self.session.break_minutes)} on break")
        if self.session.status != FINISHED:
            parts.append(self.status_label.lower())
        return " - ".join(parts)


@dataclass(frozen=True, slots=True)
class SubjectTotal:
    """How long one named subject had, over the period being shown."""

    subject: str
    seconds: int

    @property
    def minutes(self) -> int:
        return self.seconds // 60

    @property
    def label(self) -> str:
        return format_duration(self.minutes)


@dataclass(frozen=True, slots=True)
class DayFocus:
    """The daily focus summary: what today added up to."""

    day: date
    sessions: int = 0
    focus_seconds: int = 0
    break_seconds: int = 0
    longest_seconds: int = 0
    subjects: tuple[SubjectTotal, ...] = ()

    @property
    def is_empty(self) -> bool:
        return self.sessions == 0

    @property
    def minutes(self) -> int:
        return self.focus_seconds // 60

    @property
    def total_label(self) -> str:
        return format_duration(self.minutes) if self.minutes else "Nothing yet"

    @property
    def break_minutes(self) -> int:
        return self.break_seconds // 60

    @property
    def longest_label(self) -> str:
        return format_duration(self.longest_seconds // 60)

    @property
    def summary(self) -> str:
        if self.is_empty:
            return "No study recorded today"
        count = f"{self.sessions} session" if self.sessions == 1 else f"{self.sessions} sessions"
        return f"{self.total_label} across {count}"


@dataclass(frozen=True, slots=True)
class BreakPrompt:
    """An optional suggestion to get up, and the reason it was made."""

    minutes: int
    reason: str
    #: What is in the way, when there is something. Then no prompt is made.
    blocked_by: str | None = None


@dataclass(frozen=True, slots=True)
class StudyOverview:
    """Everything the Study page prints, read in one pass."""

    today: DayFocus
    history: tuple[FocusEntry, ...] = ()
    daily: tuple[tuple[date, int], ...] = ()
    subjects: tuple[SubjectTotal, ...] = ()
    running: FocusSession | None = None
    prompt: BreakPrompt | None = None

    @property
    def is_empty(self) -> bool:
        return not self.history and self.today.is_empty and self.running is None

    @property
    def fortnight_minutes(self) -> int:
        return sum(seconds for _day, seconds in self.daily) // 60


class StudyService:
    """Starts, records and closes focus sessions, and reads them back."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ------------------------------------------------------------ the timer

    def start(
        self,
        *,
        planned_minutes: int = DEFAULT_FOCUS_MINUTES,
        subject: str | None = None,
        day: date | None = None,
        now: str | None = None,
    ) -> FocusSession:
        """Begin a session. The row exists from this moment on."""
        self.reconcile()
        minutes = max(MIN_FOCUS_MINUTES, min(MAX_FOCUS_MINUTES, planned_minutes))
        session = FocusSession(
            occurred_on=day or today_date(),
            started_at=now or iso_now(),
            planned_minutes=minutes,
            subject=(subject or "").strip() or None,
        )
        started = self._data.focus.start(session)
        logger.info("Focus session started: %s minutes", minutes)
        return started

    def record(self, session_id: int, *, focus_seconds: int, break_seconds: int = 0) -> None:
        """Save the clock as it runs, so a crash costs seconds, not the session."""
        self._data.focus.record_progress(
            session_id,
            focus_seconds=max(0, focus_seconds),
            break_seconds=max(0, break_seconds),
        )

    def finish(
        self,
        session_id: int,
        *,
        focus_seconds: int,
        break_seconds: int = 0,
        notes: str | None = None,
        now: str | None = None,
    ) -> FocusSession | None:
        """Close a session that ran to the end of what was planned."""
        return self._close(
            session_id,
            status=FINISHED,
            focus_seconds=focus_seconds,
            break_seconds=break_seconds,
            notes=notes,
            now=now,
        )

    def stop(
        self,
        session_id: int,
        *,
        focus_seconds: int,
        break_seconds: int = 0,
        notes: str | None = None,
        now: str | None = None,
    ) -> FocusSession | None:
        """Close a session the student ended early. It keeps what it ran."""
        return self._close(
            session_id,
            status=STOPPED,
            focus_seconds=focus_seconds,
            break_seconds=break_seconds,
            notes=notes,
            now=now,
        )

    def _close(
        self,
        session_id: int,
        *,
        status: str,
        focus_seconds: int,
        break_seconds: int,
        notes: str | None,
        now: str | None,
    ) -> FocusSession | None:
        closed = self._data.focus.close(
            session_id,
            status=status,
            ended_at=now or iso_now(),
            focus_seconds=max(0, focus_seconds),
            break_seconds=max(0, break_seconds),
            notes=notes,
        )
        if closed is not None:
            logger.info(
                "Focus session %s: %s (%s min)", session_id, status, closed.focus_minutes
            )
        return closed

    def set_notes(self, session_id: int, notes: str | None) -> FocusSession | None:
        """A note can be written after the fact; the clock cannot."""
        return self._data.focus.set_notes(session_id, (notes or "").strip() or None)

    def delete(self, session_id: int) -> bool:
        return self._data.focus.delete(session_id)

    def running(self) -> FocusSession | None:
        """The session this run of Pulse is counting, if there is one."""
        sessions = self._data.focus.list_running()
        return sessions[-1] if sessions else None

    def reconcile(self, *, now: str | None = None) -> tuple[FocusSession, ...]:
        """Close sessions left running by a previous run of the application.

        They keep the seconds they had reached when Pulse last wrote them
        down. Nothing is invented to fill the gap between that and now: the
        application cannot know whether the student kept working.
        """
        closed: list[FocusSession] = []
        for session in self._data.focus.list_running():
            if session.id is None:  # pragma: no cover - stored rows carry an id
                continue
            shut = self._data.focus.close(
                session.id,
                status=INTERRUPTED,
                ended_at=now or iso_now(),
            )
            if shut is not None:
                closed.append(shut)
        if closed:
            logger.info("Closed %s focus session(s) left running", len(closed))
        return tuple(closed)

    # ------------------------------------------------------------- the reads

    def day(self, day: date | None = None) -> DayFocus:
        """The daily focus summary."""
        when = day or today_date()
        sessions = [
            session
            for session in self._data.focus.list_for_day(when)
            if session.status != RUNNING
        ]
        if not sessions:
            return DayFocus(day=when)
        subjects: dict[str, int] = {}
        for session in sessions:
            if session.subject:
                subjects[session.subject] = subjects.get(session.subject, 0) + session.focus_seconds
        return DayFocus(
            day=when,
            sessions=len(sessions),
            focus_seconds=sum(session.focus_seconds for session in sessions),
            break_seconds=sum(session.break_seconds for session in sessions),
            longest_seconds=max(session.focus_seconds for session in sessions),
            subjects=tuple(
                SubjectTotal(subject, seconds)
                # Longest first, and alphabetical where two are level, so the
                # order never changes between two reads of the same day.
                for subject, seconds in sorted(
                    subjects.items(), key=lambda item: (-item[1], item[0])
                )
            ),
        )

    def history(self, limit: int = HISTORY_SESSIONS) -> tuple[FocusEntry, ...]:
        return tuple(
            FocusEntry(session) for session in self._data.focus.list_recent(limit=limit)
        )

    def daily_minutes(self, *, days: int = HISTORY_DAYS, today: date | None = None):
        """``(day, minutes)`` for the fortnight, including the empty days."""
        end = today or today_date()
        start = end - timedelta(days=days - 1)
        stored = self._data.focus.daily_seconds(start, end)
        return tuple(
            (start + timedelta(days=offset), stored.get(start + timedelta(days=offset), 0) // 60)
            for offset in range(days)
        )

    def subjects(self, *, days: int = HISTORY_DAYS, today: date | None = None):
        end = today or today_date()
        start = end - timedelta(days=days - 1)
        return tuple(
            SubjectTotal(subject, seconds)
            for subject, seconds in self._data.focus.subject_seconds(start, end).items()
        )

    def known_subjects(self) -> list[str]:
        """Subjects already used, so the form can offer them back."""
        return self._data.focus.subjects_seen()

    def overview(
        self, *, today: date | None = None, clock: time | None = None
    ) -> StudyOverview:
        when = today or today_date()
        return StudyOverview(
            today=self.day(when),
            history=self.history(),
            daily=self.daily_minutes(today=when),
            subjects=self.subjects(today=when),
            running=self.running(),
            prompt=self.break_prompt(day=when, clock=clock),
        )

    # --------------------------------------------------------- the one nudge

    def break_prompt(
        self, *, day: date | None = None, clock: time | None = None
    ) -> BreakPrompt | None:
        """Suggest getting up, once the day's studying has earned it.

        The suggestion is never made over the top of something in the
        timetable: an examination, a lesson or any other commitment the
        student has written down comes first, and the prompt says so instead
        of talking over it.
        """
        when = day or today_date()
        studied = self._data.focus.seconds_on(when) // 60
        if studied < BREAK_AFTER_MINUTES:
            return None

        now = clock or datetime.now().time()
        busy = self._commitment_at(when, now)
        reason = (
            f"{format_duration(studied)} of study recorded today. "
            f"A {BREAK_WALK_MINUTES} minute walk is enough to reset - "
            "it is a suggestion, not a target."
        )
        if busy is not None:
            return BreakPrompt(
                minutes=BREAK_WALK_MINUTES,
                reason=reason,
                blocked_by=f"{busy.title} until {format_time(busy.end_time)}",
            )
        return BreakPrompt(minutes=BREAK_WALK_MINUTES, reason=reason)

    def _commitment_at(self, day: date, clock: time) -> SchoolScheduleEntry | None:
        """Whatever the student has timetabled over this moment."""
        for entry in self._data.schedule.list_for_day(day.weekday()):
            if entry.start_time <= clock < entry.end_time:
                return entry
        return None


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:  # pragma: no cover - stored values are ISO
        return None
