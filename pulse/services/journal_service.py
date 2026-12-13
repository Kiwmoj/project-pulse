"""The Fitness Journal: what the student wrote, and nothing Pulse added.

The journal is the one place in Pulse where the records are prose rather
than numbers, and the rules that follow from that are simple:

* Nothing is ever written on the student's behalf. There is no generated
  entry, no automatic summary posing as a reflection, and no mood inferred
  from the day's training.
* Editing keeps the original date and notes that it was edited; it never
  silently rewrites history.
* Deleting asks first, and takes the entry's tags with it rather than
  leaving them behind to be matched by a filter.
* Entries stay in the local database. There is nothing in this module that
  sends them anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import format_relative_date, today as today_date
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import JournalEntry, clean_tags
from pulse.services.catalog import activity_type

logger = get_logger(__name__)

#: The periods the page can filter by: (label, key, days back or None).
ALL_TIME: Final[str] = "all"
PERIOD_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("All", ALL_TIME),
    ("30 days", "30"),
    ("90 days", "90"),
    ("This year", "year"),
)
#: How many entries the page lists before it asks for a narrower filter.
PAGE_SIZE: Final[int] = 60
#: Moods, in the student's words.
MOOD_WORDS: Final[tuple[str, ...]] = ("Rough", "Flat", "Fine", "Good", "Brilliant")


def mood_word(value: int | None) -> str:
    return "Not said" if value is None else MOOD_WORDS[max(1, min(5, value)) - 1]


@dataclass(frozen=True, slots=True)
class EntryCard:
    """One entry, ready to print, with the activity it reflects on."""

    entry: JournalEntry
    activity_label: str | None = None

    @property
    def id(self) -> int | None:
        return self.entry.id

    @property
    def heading(self) -> str:
        return self.entry.heading

    @property
    def when_label(self) -> str:
        return format_relative_date(self.entry.entry_date)

    @property
    def meta(self) -> str:
        parts = [self.when_label]
        if self.entry.mood is not None:
            parts.append(mood_word(self.entry.mood).lower())
        if self.activity_label:
            parts.append(self.activity_label)
        if self.entry.was_edited:
            parts.append("edited")
        return " - ".join(parts)


@dataclass(frozen=True, slots=True)
class JournalOverview:
    """Everything the Journal page prints, read in one pass."""

    cards: tuple[EntryCard, ...] = ()
    total_entries: int = 0
    days_written: int = 0
    milestones: int = 0
    tags: tuple[tuple[str, int], ...] = ()
    #: True when the database holds entries but none match the filters.
    filtered_out: bool = False

    @property
    def is_empty(self) -> bool:
        return self.total_entries == 0

    @property
    def summary(self) -> str:
        if not self.total_entries:
            return "Nothing written yet"
        entries = "entry" if self.total_entries == 1 else "entries"
        days = "day" if self.days_written == 1 else "days"
        line = f"{self.total_entries} {entries} across {self.days_written} {days}"
        if self.milestones == 1:
            return f"{line}, one marked as a milestone"
        if self.milestones:
            return f"{line}, {self.milestones} marked as milestones"
        return line


class JournalService:
    """Reads and writes journal entries, and the tags that organise them."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ---------------------------------------------------------------- writes

    def create(
        self,
        *,
        body: str,
        day: date | None = None,
        title: str | None = None,
        mood: int | None = None,
        tags: tuple[str, ...] | list[str] = (),
        activity_id: int | None = None,
        is_milestone: bool = False,
    ) -> JournalEntry:
        entry = JournalEntry(
            entry_date=day or today_date(),
            title=(title or "").strip() or None,
            body=body.strip(),
            mood=mood,
            tags=clean_tags(tags),
            activity_id=activity_id,
            is_milestone=is_milestone,
        )
        saved = self._data.journal.add(entry)
        logger.info("Journal entry written for %s", saved.entry_date)
        return saved

    def update(self, entry: JournalEntry) -> JournalEntry:
        """Save an edited entry, keeping its original date and id."""
        return self._data.journal.save(entry)

    def remove(self, entry_id: int) -> bool:
        removed = self._data.journal.delete(entry_id)
        if removed:
            logger.info("Journal entry %s removed", entry_id)
        return removed

    def mark_milestone(self, entry_id: int, is_milestone: bool = True) -> bool:
        return self._data.journal.set_milestone(entry_id, is_milestone)

    # ----------------------------------------------------------------- reads

    def get(self, entry_id: int) -> JournalEntry | None:
        return self._data.journal.get(entry_id)

    def tags(self) -> tuple[tuple[str, int], ...]:
        return tuple(self._data.journal.tag_counts().items())

    def milestones(self) -> tuple[EntryCard, ...]:
        return tuple(self._card(entry) for entry in self._data.journal.list_milestones())

    def entries(
        self,
        *,
        search: str = "",
        tag: str | None = None,
        period: str = ALL_TIME,
        milestones_only: bool = False,
        today: date | None = None,
    ) -> tuple[EntryCard, ...]:
        """The entries matching every filter given, newest first."""
        stored = (
            self._data.journal.list_with_tag(tag)
            if tag
            else self._data.journal.list_all()
        )
        start = _period_start(period, today or today_date())
        matching = [
            entry
            for entry in stored
            if (start is None or entry.entry_date >= start)
            and (not milestones_only or entry.is_milestone)
            and entry.matches(search)
        ]
        return tuple(self._card(entry) for entry in matching[:PAGE_SIZE])

    def overview(
        self,
        *,
        search: str = "",
        tag: str | None = None,
        period: str = ALL_TIME,
        milestones_only: bool = False,
        today: date | None = None,
    ) -> JournalOverview:
        cards = self.entries(
            search=search,
            tag=tag,
            period=period,
            milestones_only=milestones_only,
            today=today,
        )
        total = self._data.journal.count()
        return JournalOverview(
            cards=cards,
            total_entries=total,
            days_written=len(self._data.journal.list_days()),
            milestones=self._data.journal.count_milestones(),
            tags=self.tags(),
            filtered_out=bool(total and not cards),
        )

    def day_activities(self, day: date | None = None) -> tuple[tuple[int, str], ...]:
        """Today's recorded activities, as ``(id, label)`` for the form."""
        return tuple(
            (activity.id, f"{activity.title} ({activity.duration_minutes} min)")
            for activity in self._data.activities.list_for_date(day or today_date())
            if activity.id is not None
        )

    # ------------------------------------------------------------- internals

    def _card(self, entry: JournalEntry) -> EntryCard:
        label = None
        if entry.activity_id is not None:
            activity = self._data.activities.get(entry.activity_id)
            if activity is not None:
                label = f"after a {activity_type(activity.activity_type).label.lower()}"
        return EntryCard(entry=entry, activity_label=label)


def _period_start(period: str, today: date) -> date | None:
    if period == "year":
        return date(today.year, 1, 1)
    if period.isdigit():
        return today - timedelta(days=int(period) - 1)
    return None
