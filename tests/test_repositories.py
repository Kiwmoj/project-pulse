"""Repository reads, writes and aggregates."""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest

from pulse.core.errors import RecordNotFoundError
from pulse.data.context import DataContext
from pulse.data.models import (
    Achievement,
    Activity,
    JournalEntry,
    SchoolScheduleEntry,
    UserProfile,
    Workout,
)


# ------------------------------------------------------------------- profile


def test_profile_is_created_then_updated(context: DataContext) -> None:
    assert context.profiles.get_active() is None

    saved = context.profiles.save(UserProfile(display_name="Alex", grade_level=11))
    assert saved.id is not None
    assert context.profiles.count() == 1

    renamed = context.profiles.set_display_name("Alexandra")
    assert renamed.id == saved.id
    assert context.profiles.count() == 1
    assert context.profiles.get_active().display_name == "Alexandra"  # type: ignore[union-attr]


def test_set_display_name_creates_a_profile_on_a_fresh_install(context: DataContext) -> None:
    profile = context.profiles.set_display_name("Sam")
    assert profile.display_name == "Sam"
    assert context.profiles.count() == 1


# ------------------------------------------------------------------ settings


def test_settings_round_trip_types(context: DataContext) -> None:
    repo = context.settings
    repo.set("a.string", "graphite")
    repo.set("a.bool", True)
    repo.set("a.int", 6)
    repo.set("a.list", ["x", "y"])

    assert repo.get_str("a.string") == "graphite"
    assert repo.get_bool("a.bool") is True
    assert repo.get_int("a.int") == 6
    assert repo.get("a.list") == ["x", "y"]
    assert repo.get("missing", "fallback") == "fallback"


def test_settings_overwrite_keeps_one_row(context: DataContext) -> None:
    context.settings.set("theme", "graphite")
    context.settings.set("theme", "daylight")
    assert context.settings.count() == 1
    assert context.settings.get_str("theme") == "daylight"


def test_set_many_is_atomic(context: DataContext) -> None:
    context.settings.set_many({"one": 1, "two": 2})
    assert context.settings.get_all() == {"one": 1, "two": 2}


def test_typed_getters_fall_back_on_the_wrong_type(context: DataContext) -> None:
    context.settings.set("count", "not a number")
    assert context.settings.get_int("count", 3) == 3


def test_settings_remove(context: DataContext) -> None:
    context.settings.set("gone", 1)
    assert context.settings.remove("gone") is True
    assert context.settings.remove("gone") is False
    assert not context.settings.has("gone")


# ------------------------------------------------------------------ activity


def test_activity_add_and_read_back(context: DataContext, today: date) -> None:
    stored = context.activities.add(
        Activity(
            title="Morning run",
            activity_type="run",
            occurred_on=today,
            duration_minutes=30,
            intensity="high",
        )
    )
    assert stored.id is not None
    assert stored.created_at is not None
    assert context.activities.get(stored.id) == stored


def test_activity_aggregates(seeded: DataContext, today: date) -> None:
    activities = seeded.activities
    start = today - timedelta(days=6)

    assert activities.count() == 4
    assert activities.total_minutes_between(start, today) == 125
    assert activities.count_between(today, today) == 2
    assert activities.minutes_by_day(start, today) == {
        today: 45,
        today - timedelta(days=1): 20,
        today - timedelta(days=2): 60,
    }
    assert activities.active_dates(start, today)[0] == today
    assert activities.last_activity_date() == today


def test_activity_listing_order(seeded: DataContext, today: date) -> None:
    recent = seeded.activities.list_recent(limit=2)
    assert len(recent) == 2
    assert all(item.occurred_on == today for item in recent)

    window = seeded.activities.list_between(today - timedelta(days=2), today)
    assert [item.occurred_on for item in window] == sorted(
        item.occurred_on for item in window
    )


def test_activity_add_many_is_counted(context: DataContext, today: date) -> None:
    created = context.activities.add_many(
        [Activity(title=f"Walk {n}", occurred_on=today, duration_minutes=5) for n in range(3)]
    )
    assert created == 3
    assert context.activities.count() == 3
    assert context.activities.add_many([]) == 0


def test_empty_aggregates_return_zero(context: DataContext, today: date) -> None:
    assert context.activities.total_minutes_between(today, today) == 0
    assert context.activities.minutes_by_day(today, today) == {}
    assert context.activities.last_activity_date() is None


# ------------------------------------------------------------------ schedule


def test_schedule_day_queries(seeded: DataContext, today: date) -> None:
    day = today.weekday()
    assert seeded.schedule.count_for_day(day) == 2
    assert [entry.title for entry in seeded.schedule.list_for_day(day)] == [
        "Biology",
        "Mathematics",
    ]
    upcoming = seeded.schedule.list_upcoming_on_day(day, time(10, 0))
    assert [entry.title for entry in upcoming] == ["Mathematics"]
    assert seeded.schedule.list_upcoming_on_day(day, time(23, 0)) == []


def test_schedule_entries_sort_by_start_time(context: DataContext) -> None:
    context.schedule.add(
        SchoolScheduleEntry(title="Late", day_of_week=1, start_time="15:00", end_time="16:00")
    )
    context.schedule.add(
        SchoolScheduleEntry(title="Early", day_of_week=1, start_time="08:00", end_time="09:00")
    )
    assert [entry.title for entry in context.schedule.list_all()] == ["Early", "Late"]


# ------------------------------------------------------------------ workouts


def test_workout_crud(context: DataContext) -> None:
    saved = context.workouts.add(Workout(name="Full body", focus="strength"))
    assert saved.id is not None
    assert context.workouts.rename(saved.id, "Full body base").name == "Full body base"  # type: ignore[union-attr]
    assert [w.name for w in context.workouts.list_recent()] == ["Full body base"]
    assert context.workouts.delete(saved.id) is True
    assert context.workouts.count() == 0


# -------------------------------------------------------------- achievements


def test_achievement_unlocking_is_idempotent(context: DataContext) -> None:
    context.achievements.add(Achievement(code="first_steps", title="First Steps"))
    first = context.achievements.unlock("first_steps", when="2026-03-11T08:00:00")
    second = context.achievements.unlock("first_steps", when="2026-04-01T08:00:00")

    assert first is not None and first.is_unlocked
    assert second is not None
    assert second.unlocked_at == "2026-03-11T08:00:00"
    assert context.achievements.count_unlocked() == 1


def test_unlocking_an_unknown_code_is_a_no_op(context: DataContext) -> None:
    assert context.achievements.unlock("nothing_here") is None


def test_achievement_lookup(context: DataContext) -> None:
    context.achievements.add(Achievement(code="early_riser", title="Early Riser"))
    assert context.achievements.get_by_code("early_riser") is not None
    assert context.achievements.get_by_code("missing") is None
    assert context.achievements.list_unlocked() == []


# ------------------------------------------------------------------- journal


def test_journal_entries(context: DataContext, today: date) -> None:
    first = context.journal.add(JournalEntry(entry_date=today, body="Felt strong."))
    context.journal.add(
        JournalEntry(entry_date=today - timedelta(days=1), body="Tired but fine.")
    )

    assert context.journal.count() == 2
    assert context.journal.latest().entry_date == today  # type: ignore[union-attr]
    assert len(context.journal.list_for_date(today)) == 1

    updated = context.journal.update_body(first.id, "Felt strong, slept well.")  # type: ignore[arg-type]
    assert updated is not None and updated.body.endswith("slept well.")
    assert context.journal.update_body(999, "nothing") is None


def test_journal_rejects_an_empty_body_on_update(context: DataContext, today: date) -> None:
    entry = context.journal.add(JournalEntry(entry_date=today, body="Something"))
    with pytest.raises(Exception):
        context.journal.update_body(entry.id, "   ")  # type: ignore[arg-type]


# ---------------------------------------------------------------- base class


def test_delete_and_exists(context: DataContext, today: date) -> None:
    activity = context.activities.add(Activity(title="Run", occurred_on=today))
    assert context.activities.exists(activity.id)  # type: ignore[arg-type]
    assert context.activities.delete(activity.id) is True  # type: ignore[arg-type]
    assert context.activities.delete(activity.id) is False  # type: ignore[arg-type]
    assert not context.activities.exists(activity.id)  # type: ignore[arg-type]


def test_require_delete_raises_for_a_missing_row(context: DataContext) -> None:
    with pytest.raises(RecordNotFoundError):
        context.activities.require_delete(4242)


def test_clear_empties_a_table(seeded: DataContext) -> None:
    removed = seeded.activities.clear()
    assert removed == 4
    assert seeded.activities.count() == 0


# ---------------------------------------------------------------- the context


def test_context_describe_reports_the_schema(context: DataContext) -> None:
    info = context.describe()
    assert info.schema_version == info.target_schema_version
    assert info.migrations_applied >= 1
    assert "activities" in info.row_counts
    assert info.size_display.endswith(("bytes", "KB", "MB"))


def test_context_is_empty_only_before_any_records(context: DataContext, today: date) -> None:
    assert context.is_empty()
    context.activities.add(Activity(title="Run", occurred_on=today))
    assert not context.is_empty()


def test_a_treadmill_session_round_trips_with_its_incline(
    context: DataContext, today: date
) -> None:
    saved = context.activities.add(
        Activity(
            title="Treadmill intervals",
            activity_type="treadmill",
            occurred_on=today,
            duration_minutes=35,
            distance_km=6.8,
            incline_percent=4.5,
        )
    )
    read_back = context.activities.get(saved.id)
    assert read_back is not None
    assert read_back.incline_percent == 4.5
    assert read_back.distance_km == 6.8
    assert read_back.average_speed_kmh == pytest.approx(6.8 / (35 / 60))
