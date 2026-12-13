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


# ----------------------------------------------------------------- treadmill


def test_a_treadmill_session_can_carry_an_incline() -> None:
    session = Activity(
        title="Treadmill intervals",
        activity_type="treadmill",
        occurred_on=date(2026, 3, 11),
        duration_minutes=35,
        distance_km=6.8,
        incline_percent=4.0,
    )
    assert session.supports_incline
    assert session.incline_percent == 4.0


def test_an_incline_is_refused_where_it_means_nothing() -> None:
    """A walk outdoors has no gradient the student set, so it stores none."""
    with pytest.raises(ValidationError):
        Activity(
            title="Walk home",
            activity_type="walk",
            occurred_on=date(2026, 3, 11),
            duration_minutes=20,
            distance_km=1.6,
            incline_percent=2.0,
        )


def test_an_incline_is_bounded() -> None:
    with pytest.raises(ValidationError):
        Activity(
            title="Treadmill",
            activity_type="treadmill",
            occurred_on=date(2026, 3, 11),
            duration_minutes=20,
            incline_percent=60.0,
        )


def test_average_speed_comes_from_the_distance_and_the_time() -> None:
    session = Activity(
        title="Treadmill steady",
        activity_type="treadmill",
        occurred_on=date(2026, 3, 11),
        duration_minutes=30,
        distance_km=5.0,
    )
    assert session.average_speed_kmh == pytest.approx(10.0)
    assert session.pace_minutes_per_km == pytest.approx(6.0)


def test_average_speed_is_absent_when_nothing_was_measured() -> None:
    """A session with no distance reports no speed rather than a zero."""
    session = Activity(
        title="Strength session",
        activity_type="strength",
        occurred_on=date(2026, 3, 11),
        duration_minutes=45,
    )
    assert session.average_speed_kmh is None

    unmeasured = Activity(
        title="Treadmill",
        activity_type="treadmill",
        occurred_on=date(2026, 3, 11),
        duration_minutes=0,
        distance_km=3.0,
    )
    assert unmeasured.average_speed_kmh is None
