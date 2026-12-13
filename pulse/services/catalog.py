"""The shared vocabulary of activity types and schedule categories.

One table, used by every layer: the feed's filters, the calendar's colour
coding, the recommendation engine's wording and the logging dialog all read
from here, so a new activity type is added in exactly one place.

The entries name a colour *role* and an icon *name* rather than a colour or a
pixmap, which keeps this module free of Qt and free of any one theme.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class ActivityTypeInfo:
    """Everything the application needs to know about one activity type."""

    key: str
    label: str
    icon: str
    color_role: str
    supports_distance: bool
    #: Used in generated sentences, e.g. "time for a short walk".
    phrase: str
    #: Whether a gradient belongs to this type. Only a machine that sets its
    #: own gradient reports one. ``tests/test_services.py`` checks this stays
    #: in step with ``INCLINE_TYPES`` on the model.
    supports_incline: bool = False


ACTIVITY_TYPES: Final[tuple[ActivityTypeInfo, ...]] = (
    ActivityTypeInfo("walk", "Walk", "walk", "hue_teal", True, "a walk"),
    ActivityTypeInfo("run", "Run", "run", "hue_blue", True, "a run"),
    ActivityTypeInfo("cycle", "Cycle", "cycle", "hue_violet", True, "a ride"),
    ActivityTypeInfo(
        "treadmill",
        "Treadmill",
        "treadmill",
        "hue_blue",
        True,
        "a treadmill run",
        supports_incline=True,
    ),
    ActivityTypeInfo("strength", "Strength", "training", "hue_amber", False, "a strength session"),
    ActivityTypeInfo("mobility", "Mobility", "mobility", "hue_green", False, "a mobility session"),
    ActivityTypeInfo("sport", "Sport", "sport", "hue_rose", False, "a game"),
    ActivityTypeInfo("study_break", "Study break", "study-break", "hue_blue", False, "a study break"),
    ActivityTypeInfo("other", "Other", "dot-grid", "hue_slate", False, "a session"),
)

_ACTIVITY_BY_KEY: Final[dict[str, ActivityTypeInfo]] = {
    info.key: info for info in ACTIVITY_TYPES
}

#: ``(label, key)`` pairs, in the order selectors should present them.
ACTIVITY_TYPE_CHOICES: Final[tuple[tuple[str, str], ...]] = tuple(
    (info.label, info.key) for info in ACTIVITY_TYPES
)


def activity_type(key: str | None) -> ActivityTypeInfo:
    """Look up a type, falling back to ``other`` for anything unknown."""
    return _ACTIVITY_BY_KEY.get(key or "", _ACTIVITY_BY_KEY["other"])


@dataclass(frozen=True, slots=True)
class ScheduleCategoryInfo:
    """One kind of timetable commitment."""

    key: str
    label: str
    icon: str
    color_role: str


SCHEDULE_CATEGORIES: Final[tuple[ScheduleCategoryInfo, ...]] = (
    ScheduleCategoryInfo("lesson", "Lesson", "book", "hue_blue"),
    ScheduleCategoryInfo("study", "Study", "pencil", "hue_violet"),
    ScheduleCategoryInfo("sport", "Sport", "sport", "hue_green"),
    ScheduleCategoryInfo("club", "Club", "users", "hue_amber"),
    ScheduleCategoryInfo("exam", "Exam", "clipboard-check", "hue_rose"),
    ScheduleCategoryInfo("other", "Other", "dot-grid", "hue_slate"),
)

_CATEGORY_BY_KEY: Final[dict[str, ScheduleCategoryInfo]] = {
    info.key: info for info in SCHEDULE_CATEGORIES
}

SCHEDULE_CATEGORY_CHOICES: Final[tuple[tuple[str, str], ...]] = tuple(
    (info.label, info.key) for info in SCHEDULE_CATEGORIES
)


def schedule_category(key: str | None) -> ScheduleCategoryInfo:
    """Look up a category, falling back to ``other``."""
    return _CATEGORY_BY_KEY.get(key or "", _CATEGORY_BY_KEY["other"])


@dataclass(frozen=True, slots=True)
class WorkoutFocusInfo:
    """One kind of training plan."""

    key: str
    label: str
    icon: str
    color_role: str
    #: The activity type a session of this plan is recorded as by default.
    #: It is a starting point in the form, not a rule: the student can change
    #: it before saving, because a cardio plan may be a run or a ride.
    activity_type: str
    #: Used in generated sentences, e.g. "a strength plan".
    phrase: str


WORKOUT_FOCUSES: Final[tuple[WorkoutFocusInfo, ...]] = (
    WorkoutFocusInfo("general", "General", "layers", "hue_slate", "other", "a plan"),
    WorkoutFocusInfo(
        "strength", "Strength", "training", "hue_amber", "strength", "a strength plan"
    ),
    WorkoutFocusInfo("cardio", "Cardio", "run", "hue_blue", "run", "a cardio plan"),
    WorkoutFocusInfo(
        "mobility", "Mobility", "mobility", "hue_green", "mobility", "a mobility plan"
    ),
    WorkoutFocusInfo(
        "recovery", "Recovery", "timer", "hue_teal", "mobility", "a recovery plan"
    ),
)

_FOCUS_BY_KEY: Final[dict[str, WorkoutFocusInfo]] = {
    info.key: info for info in WORKOUT_FOCUSES
}

WORKOUT_FOCUS_CHOICES: Final[tuple[tuple[str, str], ...]] = tuple(
    (info.label, info.key) for info in WORKOUT_FOCUSES
)


def workout_focus(key: str | None) -> WorkoutFocusInfo:
    """Look up a plan focus, falling back to ``general``."""
    return _FOCUS_BY_KEY.get(key or "", _FOCUS_BY_KEY["general"])


INTENSITY_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Low", "low"),
    ("Moderate", "moderate"),
    ("High", "high"),
)


@dataclass(frozen=True, slots=True)
class MuscleGroupInfo:
    """One part of the body a catalogue exercise works.

    Deliberately coarse. A student writing down "Goblet squat" wants to find
    it again under legs, not to pick between quadriceps and glutes, and a
    finer list would invite a precision the records do not have.
    """

    key: str
    label: str
    icon: str
    color_role: str


MUSCLE_GROUPS: Final[tuple[MuscleGroupInfo, ...]] = (
    MuscleGroupInfo("full_body", "Full body", "layers", "hue_slate"),
    MuscleGroupInfo("legs", "Legs", "walk", "hue_teal"),
    MuscleGroupInfo("push", "Push", "training", "hue_amber"),
    MuscleGroupInfo("pull", "Pull", "route", "hue_violet"),
    MuscleGroupInfo("core", "Core", "target", "hue_rose"),
    MuscleGroupInfo("cardio", "Cardio", "run", "hue_blue"),
)

_MUSCLE_BY_KEY: Final[dict[str, MuscleGroupInfo]] = {
    info.key: info for info in MUSCLE_GROUPS
}

MUSCLE_GROUP_CHOICES: Final[tuple[tuple[str, str], ...]] = tuple(
    (info.label, info.key) for info in MUSCLE_GROUPS
)


def muscle_group(key: str | None) -> MuscleGroupInfo:
    """Look up a muscle group, falling back to ``full_body``."""
    return _MUSCLE_BY_KEY.get(key or "", _MUSCLE_BY_KEY["full_body"])
