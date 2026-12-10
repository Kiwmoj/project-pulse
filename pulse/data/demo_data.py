"""Sample records for development.

This module exists so a developer can see the dashboard with data in it. It is
reachable only through ``python -m pulse --seed-demo`` and is never called by
the application itself: the shipped experience starts empty, and the UI shows
empty states rather than sample numbers.
"""

from __future__ import annotations

from datetime import date, timedelta

from pulse.core.datetime_utils import iso_now, today
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import (
    Achievement,
    Activity,
    JournalEntry,
    SchoolScheduleEntry,
    UserProfile,
    Workout,
)

logger = get_logger(__name__)

_TIMETABLE: tuple[tuple[str, str, int, str, str, str, str], ...] = (
    ("Biology", "Science", 0, "08:30", "09:20", "Lab 2", "lesson"),
    ("Mathematics", "Maths", 0, "09:30", "10:20", "Room 14", "lesson"),
    ("Physical Education", "PE", 0, "13:00", "14:20", "Sports hall", "sport"),
    ("English Literature", "English", 1, "08:30", "09:20", "Room 7", "lesson"),
    ("Chemistry", "Science", 1, "10:40", "11:30", "Lab 1", "lesson"),
    ("Study period", "Private study", 1, "13:00", "13:50", "Library", "study"),
    ("History", "Humanities", 2, "09:30", "10:20", "Room 21", "lesson"),
    ("Mathematics", "Maths", 2, "11:40", "12:30", "Room 14", "lesson"),
    ("Chess club", None, 2, "15:30", "16:30", "Room 3", "club"),
    ("Physics", "Science", 3, "08:30", "09:20", "Lab 3", "lesson"),
    ("Art", "Creative", 3, "14:30", "15:50", "Studio", "lesson"),
    ("Football training", "PE", 3, "16:00", "17:15", "Playing fields", "sport"),
    ("Geography", "Humanities", 4, "09:30", "10:20", "Room 9", "lesson"),
    ("Games", "PE", 4, "13:00", "14:50", "Playing fields", "sport"),
)

_ACTIVITY_PLAN: tuple[tuple[int, str, str, int, str, float | None], ...] = (
    (0, "Morning run", "run", 32, "moderate", 6.2),
    (0, "Mobility reset", "mobility", 12, "low", None),
    (1, "Strength session", "strength", 45, "high", None),
    (2, "Walk between lessons", "walk", 18, "low", 1.4),
    (3, "Football practice", "sport", 75, "high", None),
    (3, "Study break walk", "study_break", 10, "low", None),
    (4, "Easy cycle", "cycle", 28, "moderate", 11.8),
    (6, "Long run", "run", 52, "high", 10.4),
)

_WORKOUTS: tuple[tuple[str, str, int, str], ...] = (
    ("Full body base", "strength", 45, "Squat, hinge, push, pull, carry."),
    ("Easy aerobic", "cardio", 30, "Conversational pace, nose breathing."),
    ("Evening mobility", "mobility", 15, "Hips, ankles and thoracic spine."),
    ("Rest day flow", "recovery", 20, "Light movement and breathing."),
)

_ACHIEVEMENTS: tuple[tuple[str, str, str, str, bool], ...] = (
    ("first_steps", "First Steps", "Log your first activity.", "movement", True),
    ("seven_day_streak", "Seven Days", "Stay active seven days in a row.", "consistency", True),
    ("early_riser", "Early Riser", "Train before 07:00 five times.", "consistency", False),
    ("strong_start", "Strong Start", "Complete ten strength sessions.", "training", False),
    ("reflective", "Reflective", "Write ten journal entries.", "mindset", False),
    ("recovery_first", "Recovery First", "Log four recovery sessions.", "recovery", False),
)


def seed_demo_data(data: DataContext, *, reference: date | None = None) -> dict[str, int]:
    """Write a fortnight of plausible records. Returns a per-table count.

    Existing rows are left alone, so running it twice does not duplicate the
    timetable or the achievement catalogue.
    """
    day = reference or today()
    summary: dict[str, int] = {}

    if data.profiles.get_active() is None:
        data.profiles.save(UserProfile(display_name="Alex Carter", grade_level=11))
    summary["profile"] = data.profiles.count()

    if data.schedule.count() == 0:
        for title, subject, dow, start, end, location, category in _TIMETABLE:
            data.schedule.add(
                SchoolScheduleEntry(
                    title=title,
                    subject=subject,
                    day_of_week=dow,
                    start_time=start,
                    end_time=end,
                    location=location,
                    category=category,
                )
            )
    summary["schedule"] = data.schedule.count()

    if data.activities.count() == 0:
        activities: list[Activity] = []
        for week in range(2):
            for offset, title, kind, minutes, intensity, distance in _ACTIVITY_PLAN:
                occurred = day - timedelta(days=offset + week * 7)
                if occurred > day:
                    continue
                activities.append(
                    Activity(
                        title=title,
                        activity_type=kind,
                        occurred_on=occurred,
                        duration_minutes=minutes,
                        distance_km=distance,
                        intensity=intensity,
                    )
                )
        data.activities.add_many(activities)
    summary["activities"] = data.activities.count()

    if data.workouts.count() == 0:
        for name, focus, minutes, notes in _WORKOUTS:
            data.workouts.add(
                Workout(name=name, focus=focus, planned_minutes=minutes, notes=notes)
            )
    summary["workouts"] = data.workouts.count()

    if data.achievements.count() == 0:
        for code, title, description, category, unlocked in _ACHIEVEMENTS:
            data.achievements.add(
                Achievement(
                    code=code,
                    title=title,
                    description=description,
                    category=category,
                    unlocked_at=iso_now() if unlocked else None,
                )
            )
    summary["achievements"] = data.achievements.count()

    if data.journal.count() == 0:
        data.journal.add(
            JournalEntry(
                entry_date=day,
                title="Back on track",
                body="Short run before school. Legs felt heavy at first, fine after ten minutes.",
                mood=4,
            )
        )
        data.journal.add(
            JournalEntry(
                entry_date=day - timedelta(days=2),
                title="Busy day",
                body="Double maths and a late practice. Kept the session short on purpose.",
                mood=3,
            )
        )
    summary["journal"] = data.journal.count()

    logger.info("Demo data seeded: %s", summary)
    return summary
