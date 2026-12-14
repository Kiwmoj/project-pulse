"""The weekly report: one week, counted from the records.

The report is assembled, not calculated. Every line in it is a count of rows
that exist, and a week with nothing in a section says so in words - there is
no estimate, no projection and no figure carried over from another week to
make the page look complete. A week the student spent away from Pulse reads
as a quiet week, which is what it was.

Exports are plain: CSV is written here as text, and the PDF is rendered from
the same lines by the interface layer, so both say exactly what the report
says on screen.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from pulse.core.datetime_utils import (
    day_abbreviation,
    format_duration,
    format_full_date,
    format_short_date,
    iter_dates,
    today as today_date,
    week_bounds,
)
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.catalog import activity_type

logger = get_logger(__name__)

#: How many weeks back the report can be asked for.
MAX_WEEKS_BACK: Final[int] = 52
#: How many of the week's own entries are printed as highlights.
MAX_HIGHLIGHTS: Final[int] = 5
#: What a section says when the week holds nothing for it.
NOTHING: Final[str] = "Nothing recorded this week"


@dataclass(frozen=True, slots=True)
class ReportLine:
    """One printed line: what it is, what it says, and what it came from."""

    label: str
    value: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ReportSection:
    """A named group of lines, which may legitimately be empty."""

    title: str
    lines: tuple[ReportLine, ...] = ()
    #: Printed when there are no lines at all.
    empty_note: str = NOTHING

    @property
    def is_empty(self) -> bool:
        return not self.lines


@dataclass(frozen=True, slots=True)
class WeeklyReport:
    """A week, as the database has it."""

    start: date
    end: date
    generated_on: date
    sections: tuple[ReportSection, ...] = ()
    activities: int = 0
    minutes: int = 0
    study_minutes: int = 0
    active_days: int = 0
    is_part_week: bool = False
    #: How many stored rows of any kind the week holds. The day-by-day table
    #: always prints seven lines, so an empty week cannot be recognised by
    #: looking at the sections.
    records: int = 0

    @property
    def title(self) -> str:
        return f"Week of {format_full_date(self.start)}"

    @property
    def range_label(self) -> str:
        return f"{format_short_date(self.start)} to {format_short_date(self.end)}"

    @property
    def is_empty(self) -> bool:
        return self.records == 0

    @property
    def summary(self) -> str:
        """One honest sentence, including the honest empty one."""
        if self.is_empty:
            return "Nothing was recorded in this week."
        parts = [
            f"{self.activities} "
            + ("activity" if self.activities == 1 else "activities")
        ]
        if self.minutes:
            parts.append(format_duration(self.minutes))
        if self.active_days:
            parts.append(
                f"on {self.active_days} " + ("day" if self.active_days == 1 else "days")
            )
        sentence = ", ".join(parts)
        if self.study_minutes:
            sentence += f", and {format_duration(self.study_minutes)} of focus"
        return sentence

    @property
    def part_week_note(self) -> str:
        """Said out loud when the week has not finished yet."""
        if not self.is_part_week:
            return ""
        return (
            "This week is not over. The report covers what has been recorded "
            f"up to {format_short_date(self.generated_on)}."
        )


class ReportService:
    """Builds a week's report, and writes it out as CSV."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ----------------------------------------------------------------- weeks

    def week_start(self, *, weeks_back: int = 0, today: date | None = None) -> date:
        reference = today or today_date()
        start, _end = week_bounds(reference, week_start=0)
        return start - timedelta(weeks=max(0, min(weeks_back, MAX_WEEKS_BACK)))

    def recent_weeks(
        self, *, count: int = 8, today: date | None = None
    ) -> tuple[tuple[str, str], ...]:
        """The weeks the page offers, newest first, as (label, key) pairs."""
        reference = today or today_date()
        out: list[tuple[str, str]] = []
        for index in range(max(1, count)):
            start = self.week_start(weeks_back=index, today=reference)
            label = "This week" if index == 0 else (
                "Last week" if index == 1 else format_short_date(start)
            )
            out.append((label, str(index)))
        return tuple(out)

    # ---------------------------------------------------------------- report

    def build(
        self, *, weeks_back: int = 0, today: date | None = None
    ) -> WeeklyReport:
        reference = today or today_date()
        start = self.week_start(weeks_back=weeks_back, today=reference)
        end = start + timedelta(days=6)

        activities = self._data.activities.list_between(start, end)
        minutes = sum(item.duration_minutes for item in activities)
        active_days = len({item.occurred_on for item in activities})
        focus = [
            session
            for session in self._data.focus.list_between(start, end)
            if session.focus_seconds > 0
        ]
        study_minutes = sum(session.focus_minutes for session in focus)

        sections = (
            self._activity_section(activities, minutes, active_days),
            self._type_section(activities),
            self._day_section(activities, start, end),
            self._study_section(focus, study_minutes),
            self._quest_section(start, end),
            self._achievement_section(start, end),
            self._highlight_section(start, end),
        )
        counted = (
            len(activities)
            + len(focus)
            + sum(
                len(section.lines)
                for section in sections
                if section.title
                in {"Quests completed", "Achievements earned", "Your own highlights"}
            )
        )
        return WeeklyReport(
            start=start,
            end=end,
            generated_on=reference,
            sections=sections,
            activities=len(activities),
            minutes=minutes,
            study_minutes=study_minutes,
            active_days=active_days,
            is_part_week=start <= reference <= end,
            records=counted,
        )

    # -------------------------------------------------------------- sections

    def _activity_section(
        self, activities, minutes: int, active_days: int
    ) -> ReportSection:
        if not activities:
            return ReportSection("Activity", empty_note="No activities were recorded.")
        longest = max(activities, key=lambda item: item.duration_minutes)
        lines = [
            ReportLine("Activities completed", str(len(activities))),
            ReportLine("Total recorded", format_duration(minutes)),
            ReportLine(
                "Days with something recorded", f"{active_days} of 7"
            ),
            ReportLine(
                "Longest session",
                format_duration(longest.duration_minutes),
                longest.title,
            ),
        ]
        distance = sum(item.distance_km or 0 for item in activities)
        if distance:
            lines.append(ReportLine("Distance recorded", f"{round(distance, 2):g} km"))
        return ReportSection("Activity", tuple(lines))

    def _type_section(self, activities) -> ReportSection:
        tally: dict[str, tuple[int, int]] = {}
        for item in activities:
            count, minutes = tally.get(item.activity_type, (0, 0))
            tally[item.activity_type] = (count + 1, minutes + item.duration_minutes)
        ranked = sorted(tally.items(), key=lambda pair: (-pair[1][0], -pair[1][1]))
        lines = tuple(
            ReportLine(
                activity_type(key).label,
                f"{count} " + ("session" if count == 1 else "sessions"),
                format_duration(minutes),
            )
            for key, (count, minutes) in ranked
        )
        return ReportSection(
            "What you chose most",
            lines,
            empty_note="Nothing was recorded, so there is nothing to rank.",
        )

    def _day_section(self, activities, start: date, end: date) -> ReportSection:
        by_day: dict[date, tuple[int, int]] = {}
        for item in activities:
            count, minutes = by_day.get(item.occurred_on, (0, 0))
            by_day[item.occurred_on] = (count + 1, minutes + item.duration_minutes)
        lines = []
        for day in iter_dates(start, end):
            count, minutes = by_day.get(day, (0, 0))
            lines.append(
                ReportLine(
                    f"{day_abbreviation(day.weekday())} {format_short_date(day)}",
                    format_duration(minutes) if minutes else "-",
                    f"{count} " + ("session" if count == 1 else "sessions")
                    if count
                    else "nothing recorded",
                )
            )
        # Every day of the week is printed, including the empty ones: a week
        # with four blank days is a fact about the week, not a gap in it.
        return ReportSection("Day by day", tuple(lines))

    def _study_section(self, focus, study_minutes: int) -> ReportSection:
        if not focus:
            return ReportSection(
                "Study",
                empty_note="No focus sessions were run this week.",
            )
        subjects: dict[str, int] = {}
        for session in focus:
            name = session.subject or "No subject"
            subjects[name] = subjects.get(name, 0) + session.focus_minutes
        lines = [
            ReportLine("Focus sessions", str(len(focus))),
            ReportLine("Time focused", format_duration(study_minutes)),
        ]
        lines.extend(
            ReportLine(subject, format_duration(minutes))
            for subject, minutes in sorted(subjects.items(), key=lambda p: -p[1])
        )
        return ReportSection("Study", tuple(lines))

    def _quest_section(self, start: date, end: date) -> ReportSection:
        lines = []
        for quest in self._data.quests.list_with_status("completed"):
            day = _stamp_day(quest.completed_at)
            if day is None or not (start <= day <= end):
                continue
            lines.append(
                ReportLine(quest.title, format_short_date(day), quest.detail or "")
            )
        return ReportSection(
            "Quests completed",
            tuple(lines),
            empty_note="No quests were completed this week.",
        )

    def _achievement_section(self, start: date, end: date) -> ReportSection:
        lines = [
            ReportLine(
                item.title,
                format_short_date(item.achieved_on),
                item.description or "",
            )
            for item in self._data.achievements.list_unlocked()
            if item.achieved_on is not None and start <= item.achieved_on <= end
        ]
        return ReportSection(
            "Achievements earned",
            tuple(lines),
            empty_note="No achievements were earned this week.",
        )

    def _highlight_section(self, start: date, end: date) -> ReportSection:
        """The student's own words, never Pulse's."""
        entries = self._data.journal.list_between(start, end)
        lines = tuple(
            ReportLine(
                entry.heading,
                format_short_date(entry.entry_date),
                "Milestone" if entry.is_milestone else "",
            )
            for entry in entries[:MAX_HIGHLIGHTS]
        )
        return ReportSection(
            "Your own highlights",
            lines,
            empty_note=(
                "Nothing was written in the journal this week. Pulse does not "
                "write a highlight for you."
            ),
        )

    # ---------------------------------------------------------------- export

    def to_csv(self, report: WeeklyReport) -> str:
        """The whole report as CSV text, section by section."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["PULSE weekly report"])
        writer.writerow(["Week", report.range_label])
        writer.writerow(["Generated", format_full_date(report.generated_on)])
        if report.is_part_week:
            writer.writerow(["Note", report.part_week_note])
        writer.writerow([])
        writer.writerow(["Section", "Item", "Value", "Detail"])
        for section in report.sections:
            if section.is_empty:
                writer.writerow([section.title, section.empty_note, "", ""])
                continue
            for line in section.lines:
                writer.writerow([section.title, line.label, line.value, line.detail])
        return buffer.getvalue()

    def activities_csv(self, *, start: date, end: date) -> str:
        """Every activity row in a range, as recorded."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(
            ["Date", "Title", "Type", "Minutes", "Distance (km)", "Intensity", "Notes"]
        )
        for item in self._data.activities.list_between(start, end):
            writer.writerow(
                [
                    item.occurred_on.isoformat(),
                    item.title,
                    item.activity_type,
                    item.duration_minutes,
                    "" if item.distance_km is None else item.distance_km,
                    item.intensity,
                    item.notes or "",
                ]
            )
        return buffer.getvalue()


def _stamp_day(stamp: str | None) -> date | None:
    if not stamp:
        return None
    try:
        return date.fromisoformat(stamp[:10])
    except ValueError:
        logger.debug("Unreadable timestamp in a report: %r", stamp)
        return None
