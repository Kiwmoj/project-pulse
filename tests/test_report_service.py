"""The weekly report.

The report is assembled from rows, so most of these tests are about the
weeks where there are none: an empty section has to say it is empty, the
day-by-day table has to print the blank days, and no figure may appear that
nothing in the database produced.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import Achievement, Activity, FocusSession, JournalEntry, Quest
from pulse.services.report_service import ReportService

#: A Wednesday. The week it belongs to runs Mon 9th to Sun 15th.
TODAY = date(2026, 3, 11)
MONDAY = date(2026, 3, 9)
SUNDAY = date(2026, 3, 15)


@pytest.fixture
def reports(context: DataContext) -> ReportService:
    return ReportService(context)


def _activity(context: DataContext, **fields) -> Activity:
    defaults = {
        "title": "Evening run",
        "activity_type": "run",
        "occurred_on": TODAY,
        "duration_minutes": 40,
    }
    defaults.update(fields)
    return context.activities.add(Activity(**defaults))


def _section(report, title: str):
    return next(section for section in report.sections if section.title == title)


def _lines(report, title: str) -> dict[str, str]:
    return {line.label: line.value for line in _section(report, title).lines}


# -------------------------------------------------------------------- weeks


def test_the_report_covers_the_week_the_day_belongs_to(
    reports: ReportService, context: DataContext
) -> None:
    _activity(context, occurred_on=MONDAY)
    _activity(context, occurred_on=SUNDAY)
    _activity(context, occurred_on=MONDAY - timedelta(days=1), duration_minutes=99)

    report = reports.build(today=TODAY)

    assert report.start == MONDAY
    assert report.end == SUNDAY
    assert report.activities == 2


def test_last_week_is_the_week_before_it(
    reports: ReportService, context: DataContext
) -> None:
    _activity(context, occurred_on=MONDAY - timedelta(days=3))

    report = reports.build(weeks_back=1, today=TODAY)

    assert report.start == MONDAY - timedelta(days=7)
    assert report.activities == 1


def test_a_week_still_running_says_so(reports: ReportService) -> None:
    report = reports.build(today=TODAY)

    assert report.is_part_week
    assert "This week is not over" in report.part_week_note


def test_a_finished_week_makes_no_such_claim(reports: ReportService) -> None:
    report = reports.build(weeks_back=1, today=TODAY)

    assert not report.is_part_week
    assert report.part_week_note == ""


# ------------------------------------------------------------------ figures


def test_the_activity_section_counts_what_was_recorded(
    reports: ReportService, context: DataContext
) -> None:
    _activity(context, duration_minutes=40, distance_km=6.0)
    _activity(
        context,
        title="Long walk",
        activity_type="walk",
        duration_minutes=20,
        occurred_on=MONDAY,
        distance_km=2.0,
    )

    lines = _lines(reports.build(today=TODAY), "Activity")

    assert lines["Activities completed"] == "2"
    assert lines["Total recorded"] == "1 h"
    assert lines["Days with something recorded"] == "2 of 7"
    assert lines["Longest session"] == "40 min"
    assert lines["Distance recorded"] == "8 km"


def test_the_most_chosen_activities_are_ranked_by_how_often(
    reports: ReportService, context: DataContext
) -> None:
    for _ in range(3):
        _activity(context, activity_type="walk", duration_minutes=15)
    _activity(context, activity_type="run", duration_minutes=60)

    section = _section(reports.build(today=TODAY), "What you chose most")

    assert [line.label for line in section.lines] == ["Walk", "Run"]
    assert section.lines[0].value == "3 sessions"
    assert section.lines[1].value == "1 session"


def test_every_day_of_the_week_is_printed_including_the_empty_ones(
    reports: ReportService, context: DataContext
) -> None:
    """Four blank days is a fact about the week, not a gap in the report."""
    _activity(context, occurred_on=MONDAY)

    section = _section(reports.build(today=TODAY), "Day by day")

    assert len(section.lines) == 7
    assert section.lines[0].value == "40 min"
    assert section.lines[1].value == "-"
    assert section.lines[1].detail == "nothing recorded"


def test_study_time_is_read_from_the_sessions_that_ran(
    reports: ReportService, context: DataContext
) -> None:
    for subject, minutes in (("Physics", 50), ("Maths", 25), ("Physics", 20)):
        context.focus.start(
            FocusSession(
                occurred_on=TODAY,
                started_at=f"{TODAY.isoformat()}T16:00:00",
                planned_minutes=minutes,
                focus_seconds=minutes * 60,
                subject=subject,
                status="finished",
            )
        )

    lines = _lines(reports.build(today=TODAY), "Study")

    assert lines["Focus sessions"] == "3"
    assert lines["Time focused"] == "1 h 35 min"
    assert lines["Physics"] == "1 h 10 min"


def test_quests_and_achievements_are_counted_inside_the_week_only(
    reports: ReportService, context: DataContext
) -> None:
    quest = context.quests.add(Quest(title="Three walks"))
    context.quests.set_status(
        quest.id or 0, "completed", completed_at=f"{TODAY.isoformat()}T18:00:00"
    )
    old = context.quests.add(Quest(title="Old quest"))
    context.quests.set_status(
        old.id or 0, "completed", completed_at="2026-01-05T18:00:00"
    )
    context.achievements.add(
        Achievement(code="first_steps", title="First Steps", category="movement")
    )
    context.achievements.unlock("first_steps", achieved_on=TODAY)

    report = reports.build(today=TODAY)

    assert [line.label for line in _section(report, "Quests completed").lines] == [
        "Three walks"
    ]
    assert [line.label for line in _section(report, "Achievements earned").lines] == [
        "First Steps"
    ]


def test_the_highlights_are_the_students_own_words(
    reports: ReportService, context: DataContext
) -> None:
    context.journal.add(
        JournalEntry(
            entry_date=TODAY, title="First 10k", body="No stopping.", is_milestone=True
        )
    )

    section = _section(reports.build(today=TODAY), "Your own highlights")

    assert section.lines[0].label == "First 10k"
    assert section.lines[0].detail == "Milestone"


# ------------------------------------------------------------- empty weeks


def test_a_week_with_nothing_in_it_says_so_rather_than_printing_zeroes(
    reports: ReportService,
) -> None:
    report = reports.build(weeks_back=4, today=TODAY)

    assert report.is_empty
    assert report.summary == "Nothing was recorded in this week."
    assert _section(report, "Activity").empty_note == "No activities were recorded."
    assert _section(report, "Study").is_empty


def test_pulse_does_not_write_a_highlight_for_an_empty_week(
    reports: ReportService,
) -> None:
    note = _section(reports.build(weeks_back=4, today=TODAY), "Your own highlights")

    assert "Pulse does not write a highlight for you" in note.empty_note


def test_a_week_with_only_a_journal_entry_is_not_an_empty_week(
    reports: ReportService, context: DataContext
) -> None:
    context.journal.add(JournalEntry(entry_date=TODAY, body="Rested today."))

    report = reports.build(today=TODAY)

    assert not report.is_empty
    assert report.activities == 0


# ------------------------------------------------------------------ the CSV


def test_the_csv_holds_every_section_including_the_empty_ones(
    reports: ReportService, context: DataContext
) -> None:
    _activity(context)

    text = reports.to_csv(reports.build(today=TODAY))

    assert text.splitlines()[0] == "PULSE weekly report"
    assert "Section,Item,Value,Detail" in text
    assert "Activity,Activities completed,1," in text
    assert "Quests completed,No quests were completed this week.,," in text


def test_the_csv_of_an_empty_week_is_still_a_readable_week(
    reports: ReportService,
) -> None:
    text = reports.to_csv(reports.build(weeks_back=4, today=TODAY))

    assert "No activities were recorded." in text
    assert "nothing recorded" in text


def test_the_activity_export_writes_the_rows_as_they_are_stored(
    reports: ReportService, context: DataContext
) -> None:
    _activity(context, notes="Felt easy", distance_km=6.2)

    rows = reports.activities_csv(start=MONDAY, end=SUNDAY).splitlines()

    assert rows[0] == "Date,Title,Type,Minutes,Distance (km),Intensity,Notes"
    assert rows[1].startswith(f"{TODAY.isoformat()},Evening run,run,40,6.2,")
    assert rows[1].endswith("Felt easy")


def test_the_week_picker_names_this_week_and_last_week(
    reports: ReportService,
) -> None:
    weeks = reports.recent_weeks(count=3, today=TODAY)

    assert [label for label, _key in weeks][:2] == ["This week", "Last week"]
    assert [key for _label, key in weeks] == ["0", "1", "2"]
