"""Model validation rules."""

from __future__ import annotations

from datetime import date, time

import pytest
from pydantic import ValidationError

from pulse.data.models import (
    Achievement,
    Activity,
    JournalEntry,
    SchoolScheduleEntry,
    UserProfile,
    Workout,
)


def test_profile_requires_a_name() -> None:
    with pytest.raises(ValidationError):
        UserProfile(display_name="   ")


def test_profile_grade_level_is_bounded() -> None:
    with pytest.raises(ValidationError):
        UserProfile(display_name="Sam", grade_level=2)


def test_schedule_entry_parses_times_from_strings() -> None:
    entry = SchoolScheduleEntry(
        title="Biology", day_of_week=0, start_time="08:30", end_time="09:20"
    )
    assert entry.start_time == time(8, 30)
    assert entry.duration_minutes == 50
    assert entry.time_range == "08:30 - 09:20"


def test_schedule_entry_rejects_a_backwards_range() -> None:
    with pytest.raises(ValidationError):
        SchoolScheduleEntry(
            title="Biology", day_of_week=0, start_time="10:00", end_time="09:00"
        )


def test_schedule_entry_rejects_an_invalid_time() -> None:
    with pytest.raises(ValidationError):
        SchoolScheduleEntry(
            title="Biology", day_of_week=0, start_time="25:00", end_time="26:00"
        )


def test_schedule_entry_rejects_an_out_of_range_day() -> None:
    with pytest.raises(ValidationError):
        SchoolScheduleEntry(
            title="Biology", day_of_week=9, start_time="08:00", end_time="09:00"
        )


def test_activity_rejects_a_negative_duration() -> None:
    with pytest.raises(ValidationError):
        Activity(title="Run", occurred_on=date(2026, 3, 11), duration_minutes=-1)


def test_activity_rejects_an_unknown_intensity() -> None:
    with pytest.raises(ValidationError):
        Activity(
            title="Run",
            occurred_on=date(2026, 3, 11),
            intensity="extreme",  # type: ignore[arg-type]
        )


def test_activity_parses_an_iso_date() -> None:
    activity = Activity(title="Run", occurred_on="2026-03-11")  # type: ignore[arg-type]
    assert activity.occurred_on == date(2026, 3, 11)


def test_workout_requires_a_positive_duration() -> None:
    with pytest.raises(ValidationError):
        Workout(name="Session", planned_minutes=0)


def test_achievement_code_is_a_slug() -> None:
    with pytest.raises(ValidationError):
        Achievement(code="Not A Slug", title="Nope")
    assert not Achievement(code="first_steps", title="First Steps").is_unlocked
    assert Achievement(code="x", title="X", unlocked_at="2026-03-11T08:00:00").is_unlocked


def test_journal_entry_requires_a_body() -> None:
    with pytest.raises(ValidationError):
        JournalEntry(entry_date=date(2026, 3, 11), body="   ")


def test_journal_mood_is_bounded() -> None:
    with pytest.raises(ValidationError):
        JournalEntry(entry_date=date(2026, 3, 11), body="Fine", mood=9)


def test_to_row_serialises_dates_and_drops_the_id() -> None:
    entry = SchoolScheduleEntry(
        title="Biology", day_of_week=0, start_time="08:30", end_time="09:20", id=5
    )
    row = entry.to_row(exclude={"created_at"})
    assert "id" not in row and "created_at" not in row
    assert row["start_time"] == "08:30"

    activity = Activity(title="Run", occurred_on=date(2026, 3, 11))
    assert activity.to_row(exclude={"created_at"})["occurred_on"] == "2026-03-11"


def test_from_row_accepts_a_mapping() -> None:
    activity = Activity.from_row(
        {
            "id": 3,
            "title": "Run",
            "activity_type": "run",
            "occurred_on": "2026-03-11",
            "duration_minutes": 30,
            "intensity": "high",
            "notes": None,
            "created_at": "2026-03-11 07:00:00",
        }
    )
    assert activity.id == 3
    assert activity.occurred_on == date(2026, 3, 11)


def test_whitespace_is_stripped() -> None:
    assert UserProfile(display_name="  Sam  ").display_name == "Sam"
