"""Sample records for development.

This module exists so a developer can see the dashboard with data in it. It is
reachable only through ``python -m pulse --seed-demo`` and is never called by
the application itself: the shipped experience starts empty, and the UI shows
empty states rather than sample numbers.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from pulse.core.datetime_utils import today
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.models import (
    Assessment,
    CheckIn,
    FocusSession,
    Activity,
    Exercise,
    ExerciseSet,
    JournalEntry,
    SchoolScheduleEntry,
    UserProfile,
    Workout,
    WorkoutExercise,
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

#: How many weeks of the plan below are laid down.
_SEED_WEEKS: int = 2

#: ``(days ago, title, type, minutes, intensity, distance, incline)``.
#: ``None`` means the measurement genuinely was not taken.
_ACTIVITY_PLAN: tuple[
    tuple[int, str, str, int, str, float | None, float | None], ...
] = (
    (0, "Morning run", "run", 32, "moderate", 6.2, None),
    (0, "Mobility reset", "mobility", 12, "low", None, None),
    (1, "Strength session", "strength", 45, "high", None, None),
    (1, "Treadmill intervals", "treadmill", 35, "high", 6.8, 4.0),
    (2, "Walk between lessons", "walk", 18, "low", 1.4, None),
    (3, "Football practice", "sport", 75, "high", None, None),
    (3, "Study break walk", "study_break", 10, "low", None, None),
    (4, "Easy cycle", "cycle", 28, "moderate", 11.8, None),
    (4, "Lower body", "strength", 40, "moderate", None, None),
    (5, "Treadmill steady", "treadmill", 40, "moderate", 7.5, 1.5),
    (6, "Long run", "run", 52, "high", 10.4, None),
)

#: ``(name, muscle group, equipment)`` for the shared exercise catalogue.
_EXERCISES: tuple[tuple[str, str, str | None], ...] = (
    ("Goblet squat", "legs", "Kettlebell"),
    ("Romanian deadlift", "legs", "Dumbbells"),
    ("Press-up", "push", None),
    ("Single-arm row", "pull", "Kettlebell"),
    ("Farmer carry", "full_body", "Kettlebells"),
)

#: What each seeded strength session holds, keyed by the activity's title:
#: ``(exercise, sets, reps, weight)``. ``None`` reps means the movement is not
#: counted in repetitions - a carry is measured in metres - and ``None`` weight
#: means bodyweight, which is not the same as nought kilograms.
_STRENGTH_LOG: dict[str, tuple[tuple[str, int, int | None, float | None], ...]] = {
    "Strength session": (
        ("Goblet squat", 3, 8, 16.0),
        ("Press-up", 3, 12, None),
        ("Single-arm row", 3, 10, 16.0),
    ),
    "Lower body": (
        ("Romanian deadlift", 3, 8, 24.0),
        ("Goblet squat", 2, 10, 14.0),
        ("Farmer carry", 3, None, 32.0),
    ),
}

#: Added to the weights above for each week newer than the oldest seeded one,
#: so the progression chart has something to show.
_WEEKLY_STEP_KG: float = 2.0

#: Sessions that were started from a plan, as ``{activity title: plan name}``.
#: Starting a plan in the real application writes this link, so the seeded
#: records carry it too - without it nothing would exercise the parts of Pulse
#: that read "this session came from a plan".
_SESSIONS_FROM_PLANS: dict[str, str] = {
    "Strength session": "Full body base",
    "Lower body": "Full body base",
    "Mobility reset": "Evening mobility",
    "Easy cycle": "Easy aerobic",
}

#: ``(name, focus, planned minutes, description, exercises)`` where each
#: exercise is ``(name, sets, reps, load, rest seconds)``; ``None`` means the
#: plan genuinely does not prescribe that measurement.
_WORKOUTS: tuple[tuple[str, str, int, str, tuple[tuple[str, int | None, str | None, str | None, int | None], ...]], ...] = (
    (
        "Full body base",
        "strength",
        45,
        "Squat, hinge, push, pull, carry.",
        (
            ("Goblet squat", 3, "8-12", "16 kg", 90),
            ("Romanian deadlift", 3, "8-10", "2 x 12 kg", 90),
            ("Press-up", 3, "to failure", "Bodyweight", 60),
            ("Single-arm row", 3, "10 each side", "16 kg", 60),
            ("Farmer carry", 3, "40 m", "2 x 16 kg", 75),
        ),
    ),
    (
        "Easy aerobic",
        "cardio",
        30,
        "Conversational pace, nose breathing.",
        (
            ("Walk to warm up", None, "5 min", None, None),
            ("Easy run", None, "20 min", None, None),
            ("Walk to cool down", None, "5 min", None, None),
        ),
    ),
    (
        "Evening mobility",
        "mobility",
        15,
        "Hips, ankles and thoracic spine.",
        (
            ("90/90 hip switch", 2, "8 each side", None, 30),
            ("Ankle rock", 2, "45 s", None, 30),
            ("Thoracic opener", 2, "8 each side", None, 30),
        ),
    ),
    (
        "Rest day flow",
        "recovery",
        20,
        "Light movement and breathing.",
        (
            ("Easy spin", None, "10 min", None, None),
            ("Box breathing", None, "5 min", None, None),
        ),
    ),
)

def _link_sessions_to_plans(data: DataContext, day: date) -> int:
    """Point the seeded sessions that came from a plan back at that plan.

    Written after both are in, because the link needs the plan's identifier.
    Returns how many sessions were linked.
    """
    plans = {plan.name: plan.id for plan in data.workouts.list_all()}
    seeded_from = day - timedelta(days=_SEED_WEEKS * 7 + 7)
    linked = 0
    for activity in data.activities.list_between(seeded_from, day):
        plan_id = plans.get(_SESSIONS_FROM_PLANS.get(activity.title, ""))
        if plan_id is None or activity.id is None or activity.workout_id is not None:
            continue
        data.activities.update_columns(activity.id, {"workout_id": plan_id})
        linked += 1
    return linked


def _seed_logged_sets(data: DataContext, day: date) -> None:
    """Attach sets to the strength activities already written above.

    These hang off the activities themselves rather than adding new ones, so
    the sessions a developer sees in the feed are the same sessions the
    strength lab reads. The oldest week uses the lighter weights and each
    newer week adds a little, which is what makes a progression to look at.
    """
    entries = {
        exercise.name: exercise.id for exercise in data.exercises.list_all()
    }
    seeded_from = day - timedelta(days=_SEED_WEEKS * 7 + 7)
    for activity in data.activities.list_between(seeded_from, day):
        prescription = _STRENGTH_LOG.get(activity.title)
        if prescription is None or activity.id is None:
            continue
        weeks_old = (day - activity.occurred_on).days // 7
        step = (_SEED_WEEKS - 1 - weeks_old) * _WEEKLY_STEP_KG
        logged: list[ExerciseSet] = []
        for position, (exercise_name, sets, reps, weight) in enumerate(prescription):
            for number in range(1, sets + 1):
                logged.append(
                    ExerciseSet(
                        activity_id=activity.id,
                        exercise_id=entries.get(exercise_name),
                        exercise_name=exercise_name,
                        position=position,
                        set_number=number,
                        reps=reps,
                        weight_kg=None if weight is None else weight + step,
                    )
                )
        data.exercise_sets.replace_for_activity(activity.id, logged)


#: Focus sessions over the last fortnight: (days back, hour, minutes planned,
#: minutes actually focused, break minutes, subject, note, status).
_STUDY_PLAN: tuple[tuple[int, int, int, int, int, str, str | None, str], ...] = (
    (0, 17, 25, 25, 5, "Physics", "Past paper, section B", "finished"),
    (0, 19, 40, 31, 0, "Maths", "Stopped when it stopped going in", "stopped"),
    (1, 16, 25, 25, 5, "French", None, "finished"),
    (2, 18, 50, 50, 10, "Physics", "Fields and forces", "finished"),
    (3, 17, 25, 12, 0, "History", "Interrupted by practice", "stopped"),
    (5, 16, 40, 40, 5, "Maths", "Mechanics problems", "finished"),
    (6, 20, 25, 25, 0, "English", "Essay plan", "finished"),
    (8, 17, 50, 44, 10, "Physics", None, "stopped"),
    (9, 16, 25, 25, 5, "French", "Vocabulary", "finished"),
    (12, 18, 40, 40, 5, "Maths", None, "finished"),
)


def _seed_focus_sessions(data: DataContext, day: date) -> int:
    """A fortnight of study, including the sessions that were cut short."""
    if data.focus.count():
        return 0
    written = 0
    for (
        offset,
        hour,
        planned,
        focused,
        break_minutes,
        subject,
        note,
        status,
    ) in _STUDY_PLAN:
        occurred = day - timedelta(days=offset)
        started = datetime.combine(occurred, time(hour, 0))
        ended = started + timedelta(minutes=focused + break_minutes)
        data.focus.start(
            FocusSession(
                occurred_on=occurred,
                started_at=started.isoformat(timespec="seconds"),
                ended_at=ended.isoformat(timespec="seconds"),
                planned_minutes=planned,
                focus_seconds=focused * 60,
                break_seconds=break_minutes * 60,
                subject=subject,
                notes=note,
                status=status,
            )
        )
        written += 1
    return written


#: Exams and deadlines ahead: (days from today, title, subject, kind, start,
#: end, location, revision target in minutes, notes).
_ASSESSMENTS: tuple[
    tuple[int, str, str | None, str, time | None, time | None, str | None, int, str | None],
    ...,
] = (
    (2, "French speaking", "French", "test", time(11, 0), time(11, 30), "Room 14", 90, None),
    (
        4,
        "History essay",
        "History",
        "coursework",
        None,
        None,
        None,
        180,
        "Two sides on the causes of the 1905 revolution.",
    ),
    (
        9,
        "Physics paper 2",
        "Physics",
        "exam",
        time(9, 0),
        time(10, 45),
        "Sports hall",
        300,
        "Fields, forces and circuits. Calculator allowed.",
    ),
    (11, "Maths paper 1", "Maths", "exam", time(9, 0), time(10, 30), "Sports hall", 300, None),
)


def _seed_assessments(data: DataContext, day: date) -> int:
    if data.assessments.count():
        return 0
    for (
        offset,
        title,
        subject,
        kind,
        start,
        end,
        location,
        target,
        notes,
    ) in _ASSESSMENTS:
        data.assessments.add(
            Assessment(
                title=title,
                subject=subject,
                kind=kind,
                due_on=day + timedelta(days=offset),
                start_time=start,
                end_time=end,
                location=location,
                revision_target_minutes=target,
                notes=notes,
            )
        )
    return data.assessments.count()


#: A fortnight of check-ins: (days back, energy, sleep, readiness, soreness,
#: note). Not every day - a student does not answer every day, and the page
#: has to look right when they do not.
_CHECKINS: tuple[tuple[int, int | None, int | None, int | None, int | None, str | None], ...] = (
    (0, 3, 3, 3, 2, "Legs fine, head busy. Exams coming."),
    (1, 2, 2, 2, 4, "Sore from the hill session. Taking it easy."),
    (2, 4, 4, 4, 2, None),
    (4, 5, 4, 5, 1, "Good day."),
    (5, 3, 3, 3, 3, None),
    (7, 2, 1, 2, 3, "Late finishing coursework. Short walk only."),
    (9, 4, 4, 4, 2, None),
    (11, 3, 4, 4, 1, None),
)


def _seed_checkins(data: DataContext, day: date) -> int:
    if data.checkins.count():
        return 0
    for offset, energy, sleep, readiness, soreness, note in _CHECKINS:
        data.checkins.save(
            CheckIn(
                entry_date=day - timedelta(days=offset),
                energy=energy,
                sleep_quality=sleep,
                readiness=readiness,
                soreness=soreness,
                notes=note,
            )
        )
    return data.checkins.count()


def seed_demo_data(data: DataContext, *, reference: date | None = None) -> dict[str, int]:
    """Write a fortnight of plausible records. Returns a per-table count.

    Existing rows are left alone, so running it twice does not duplicate the
    timetable or the exercise catalogue.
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
        for week in range(_SEED_WEEKS):
            for (
                offset,
                title,
                kind,
                minutes,
                intensity,
                distance,
                incline,
            ) in _ACTIVITY_PLAN:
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
                        incline_percent=incline,
                        intensity=intensity,
                    )
                )
        data.activities.add_many(activities)
    summary["activities"] = data.activities.count()

    if data.workouts.count() == 0:
        for name, focus, minutes, notes, exercises in _WORKOUTS:
            plan = data.workouts.add(
                Workout(name=name, focus=focus, planned_minutes=minutes, notes=notes)
            )
            if plan.id is None:  # pragma: no cover - the insert returns an id
                continue
            data.workout_exercises.replace_for_workout(
                plan.id,
                [
                    WorkoutExercise(
                        workout_id=plan.id,
                        position=position,
                        name=exercise_name,
                        sets=sets,
                        reps=reps,
                        load_note=load,
                        rest_seconds=rest,
                    )
                    for position, (exercise_name, sets, reps, load, rest) in enumerate(
                        exercises
                    )
                ],
            )
    summary["workouts"] = data.workouts.count()
    summary["workout_exercises"] = data.workout_exercises.count()
    summary["sessions_from_plans"] = _link_sessions_to_plans(data, day)

    if data.exercises.count() == 0:
        for exercise_name, group, equipment in _EXERCISES:
            data.exercises.add(
                Exercise(name=exercise_name, muscle_group=group, equipment=equipment)
            )
        _seed_logged_sets(data, day)
    summary["exercises"] = data.exercises.count()
    summary["exercise_sets"] = data.exercise_sets.count()


    if data.journal.count() == 0:
        data.journal.add(
            JournalEntry(
                entry_date=day,
                title="Back on track",
                body="Short run before school. Legs felt heavy at first, fine after ten minutes.",
                mood=4,
                tags=("run", "morning"),
            )
        )
        data.journal.add(
            JournalEntry(
                entry_date=day - timedelta(days=2),
                title="Busy day",
                body="Double maths and a late practice. Kept the session short on purpose.",
                mood=3,
                tags=("school", "short"),
            )
        )
        data.journal.add(
            JournalEntry(
                entry_date=day - timedelta(days=9),
                title="First 10k without stopping",
                body=(
                    "Went out slower than usual and just kept going. "
                    "Last kilometre hurt, but I did not walk once."
                ),
                mood=5,
                is_milestone=True,
                tags=("run", "milestone", "pb"),
            )
        )
        data.journal.add(
            JournalEntry(
                entry_date=day - timedelta(days=16),
                body="Sore all week. Took three days off and came back fine.",
                mood=2,
                tags=("recovery",),
            )
        )
    summary["journal"] = data.journal.count()

    _seed_focus_sessions(data, day)
    summary["focus_sessions"] = data.focus.count()

    _seed_assessments(data, day)
    summary["assessments"] = data.assessments.count()

    _seed_checkins(data, day)
    summary["checkins"] = data.checkins.count()

    logger.info("Demo data seeded: %s", summary)
    return summary
