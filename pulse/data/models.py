"""Validated data models.

Pydantic models are the contract between the database and everything above it.
They validate on construction, so an invalid record can neither be written to
the database nor reach the UI. Phase 1 defines the shape of each entity and the
rules that are intrinsic to it; domain behaviour (streaks, scoring, plan
generation) arrives with the modules that own it in later phases.
"""

from __future__ import annotations

import re
from datetime import date, time
from sqlite3 import Row
from typing import Any, Iterable, Literal, Mapping, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from pulse.core.datetime_utils import format_time, parse_hhmm

Intensity = Literal["low", "moderate", "high"]
ActivityType = Literal[
    "walk",
    "run",
    "cycle",
    "treadmill",
    "strength",
    "mobility",
    "sport",
    "study_break",
    "other",
]
WorkoutFocus = Literal["general", "strength", "cardio", "mobility", "recovery"]
MuscleGroup = Literal[
    "full_body",
    "legs",
    "push",
    "pull",
    "core",
    "cardio",
]
ScheduleCategory = Literal["lesson", "study", "sport", "club", "exam", "other"]

#: Activity types a distance can sensibly be recorded for. Everything else
#: stores no distance at all rather than a misleading zero.
DISTANCE_TYPES: frozenset[str] = frozenset({"walk", "run", "cycle", "treadmill"})

#: Activity types an incline belongs to. A treadmill sets its own gradient and
#: reports it; a walk outdoors does not, so it stores no incline rather than a
#: zero that would read as a flat route someone actually measured.
INCLINE_TYPES: frozenset[str] = frozenset({"treadmill"})


class PulseModel(BaseModel):
    """Base model with the conventions every Pulse record follows."""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
        validate_assignment=True,
    )

    @classmethod
    def from_row(cls, row: Row | Mapping[str, Any]) -> Self:
        """Build a model from a ``sqlite3.Row`` (or any mapping)."""
        return cls.model_validate(dict(row))

    def to_row(self, *, exclude: set[str] | None = None) -> dict[str, Any]:
        """Serialise to column values SQLite can store.

        ``id`` and any field in ``exclude`` are dropped, and ``date``/``time``
        values become ISO strings.
        """
        skip = {"id"} | (exclude or set())
        data = self.model_dump(exclude=skip, mode="python")
        return {key: _to_sql(value) for key, value in data.items()}


def _to_sql(value: Any) -> Any:
    if isinstance(value, time):
        return format_time(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


class UserProfile(PulseModel):
    """The person using this installation. Exactly one profile is active."""

    id: int | None = None
    display_name: str = Field(min_length=1, max_length=60)
    grade_level: int | None = Field(default=None, ge=6, le=13)
    birth_year: int | None = Field(default=None, ge=1990, le=2030)
    created_at: str | None = None
    updated_at: str | None = None


class SchoolScheduleEntry(PulseModel):
    """A recurring weekly commitment - a lesson, study hall or practice."""

    id: int | None = None
    title: str = Field(min_length=1, max_length=80)
    subject: str | None = Field(default=None, max_length=60)
    category: ScheduleCategory = "lesson"
    day_of_week: int = Field(ge=0, le=6, description="Monday is 0, matching date.weekday()")
    start_time: time
    end_time: time
    location: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    created_at: str | None = None

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def _coerce_time(cls, value: Any) -> Any:
        if isinstance(value, str):
            return parse_hhmm(value)
        return value

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be later than start_time")
        return self

    @property
    def duration_minutes(self) -> int:
        start = self.start_time.hour * 60 + self.start_time.minute
        end = self.end_time.hour * 60 + self.end_time.minute
        return end - start

    @property
    def time_range(self) -> str:
        return f"{format_time(self.start_time)} - {format_time(self.end_time)}"

    @property
    def start_minute(self) -> int:
        """Minutes from midnight, which is what the calendar lays out on."""
        return self.start_time.hour * 60 + self.start_time.minute

    @property
    def end_minute(self) -> int:
        return self.end_time.hour * 60 + self.end_time.minute

    def overlaps(self, other: "SchoolScheduleEntry") -> bool:
        """True when two entries share any minute of the same day."""
        if self.day_of_week != other.day_of_week:
            return False
        return self.start_minute < other.end_minute and other.start_minute < self.end_minute


class Activity(PulseModel):
    """Something the student actually did: movement, sport or a study break."""

    id: int | None = None
    title: str = Field(min_length=1, max_length=80)
    activity_type: ActivityType = "other"
    occurred_on: date
    duration_minutes: int = Field(default=0, ge=0, le=1440)
    distance_km: float | None = Field(default=None, ge=0, le=1000)
    #: Treadmill gradient, as the machine reports it.
    incline_percent: float | None = Field(default=None, ge=0, le=40)
    intensity: Intensity = "moderate"
    notes: str | None = Field(default=None, max_length=500)
    #: The training plan this session was recorded from, when it was started
    #: from one. ``None`` for an activity logged on its own.
    workout_id: int | None = None
    created_at: str | None = None

    @model_validator(mode="after")
    def _distance_only_where_it_applies(self) -> Self:
        """Reject a distance on an activity type that cannot have one.

        Storing 5 km of "strength" would put a number on the dashboard that
        means nothing, so it is refused at the boundary instead.
        """
        if self.distance_km is not None and self.activity_type not in DISTANCE_TYPES:
            raise ValueError(
                f"distance_km cannot be recorded for a {self.activity_type} activity"
            )
        return self

    @model_validator(mode="after")
    def _incline_only_where_it_applies(self) -> Self:
        """Reject an incline on an activity that cannot have one."""
        if self.incline_percent is not None and self.activity_type not in INCLINE_TYPES:
            raise ValueError(
                f"incline_percent cannot be recorded for a {self.activity_type} activity"
            )
        return self

    @property
    def supports_distance(self) -> bool:
        return self.activity_type in DISTANCE_TYPES

    @property
    def supports_incline(self) -> bool:
        return self.activity_type in INCLINE_TYPES

    @property
    def average_speed_kmh(self) -> float | None:
        """Average speed, or ``None`` when there is nothing real to divide."""
        if not self.distance_km or self.duration_minutes <= 0:
            return None
        return self.distance_km / (self.duration_minutes / 60)

    @property
    def pace_minutes_per_km(self) -> float | None:
        """Pace, or ``None`` when there is nothing real to divide."""
        if not self.distance_km or self.duration_minutes <= 0:
            return None
        return self.duration_minutes / self.distance_km


class Workout(PulseModel):
    """A reusable training plan: its header. Its exercises are their own rows."""

    id: int | None = None
    name: str = Field(min_length=1, max_length=80)
    focus: WorkoutFocus = "general"
    planned_minutes: int = Field(default=30, ge=1, le=600)
    notes: str | None = Field(default=None, max_length=1000)
    created_at: str | None = None


class WorkoutExercise(PulseModel):
    """One exercise inside a training plan, at a fixed position in it.

    Every measurement is optional because plans are written at the level of
    detail their author wants: "Push-ups, 3 x 10, 60 s rest" and "Easy spin"
    are both real entries, and the second one invents nothing to fill the
    columns it does not use.
    """

    id: int | None = None
    workout_id: int | None = None
    position: int = Field(default=0, ge=0, le=200)
    name: str = Field(min_length=1, max_length=80)
    sets: int | None = Field(default=None, ge=1, le=50)
    #: Free text, because "8-12", "to failure" and "45 s" are all real answers.
    reps: str | None = Field(default=None, max_length=30)
    load_note: str | None = Field(default=None, max_length=40)
    rest_seconds: int | None = Field(default=None, ge=0, le=3600)
    notes: str | None = Field(default=None, max_length=300)
    #: The catalogue entry this row names, where it names one. A plan written
    #: before the catalogue existed keeps its own name and links to nothing.
    exercise_id: int | None = None
    created_at: str | None = None

    @property
    def prescription(self) -> str:
        """``3 x 8-12``, ``3 sets`` or ``8-12`` - whatever was actually given."""
        if self.sets and self.reps:
            return f"{self.sets} x {self.reps}"
        if self.sets:
            return f"{self.sets} {'set' if self.sets == 1 else 'sets'}"
        return self.reps or ""

    @property
    def rest_label(self) -> str:
        """``60 s`` or ``2 min`` rest, or an empty string if none was set."""
        if self.rest_seconds is None:
            return ""
        if self.rest_seconds < 90 or self.rest_seconds % 60:
            return f"{self.rest_seconds} s"
        return f"{self.rest_seconds // 60} min"

    def detail(self, separator: str = "  -  ") -> str:
        """The parts that were filled in, joined; empty when none were."""
        parts = [
            part
            for part in (
                self.prescription,
                self.load_note or "",
                f"{self.rest_label} rest" if self.rest_label else "",
            )
            if part
        ]
        return separator.join(parts)


class Achievement(PulseModel):
    """A milestone, its rule, and whether the records have met it yet.

    ``rule`` and ``target`` are what the achievement engine counts towards;
    they are defined in code and written onto the row, so the catalogue can
    change between builds without the record of what was earned changing with
    it. ``achieved_on`` is the day the records say it was earned, which is not
    always the day Pulse noticed - ``unlocked_at`` is that.
    """

    id: int | None = None
    code: str = Field(min_length=1, max_length=50, pattern=r"^[a-z0-9_]+$")
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    category: str = Field(default="general", max_length=40)
    #: The rule that unlocks it. ``None`` on a row from a build that had none.
    rule: str | None = Field(default=None, max_length=40)
    target: int = Field(default=1, ge=1, le=100000)
    xp_reward: int = Field(default=0, ge=0, le=1000)
    position: int = Field(default=0, ge=0, le=1000)
    achieved_on: date | None = None
    unlocked_at: str | None = None
    created_at: str | None = None

    @property
    def is_unlocked(self) -> bool:
        return bool(self.unlocked_at)


#: What a tag may contain once it has been tidied up.
TAG_PATTERN = re.compile(r"[^a-z0-9 +#-]")
#: The most tags one entry can carry.
MAX_TAGS = 8
#: The longest a single tag may be.
MAX_TAG_LENGTH = 24


def clean_tag(raw: str) -> str:
    """One tag, lower-cased and stripped of anything that is not a word.

    Tags are matched exactly, so "Hills", "hills " and "#hills" have to end
    up as the same string or filtering quietly splits one tag into three.
    """
    tag = TAG_PATTERN.sub("", raw.strip().lower().lstrip("#"))
    return " ".join(tag.split())[:MAX_TAG_LENGTH]


def clean_tags(raw: Iterable[str]) -> tuple[str, ...]:
    """Tidy, de-duplicate and sort tags, keeping at most :data:`MAX_TAGS`."""
    seen: list[str] = []
    for item in raw:
        tag = clean_tag(item)
        if tag and tag not in seen:
            seen.append(tag)
    return tuple(sorted(seen)[:MAX_TAGS])


class JournalEntry(PulseModel):
    """A reflection entry. ``mood`` is an optional 1-5 self-rating.

    ``tags`` is not a column: the tags live in their own table and the
    repository fills this in. ``is_milestone`` marks an entry the student
    called a milestone, which is the only kind of milestone Pulse has - one
    somebody wrote something about.
    """

    id: int | None = None
    entry_date: date
    title: str | None = Field(default=None, max_length=80)
    body: str = Field(min_length=1, max_length=4000)
    mood: int | None = Field(default=None, ge=1, le=5)
    is_milestone: bool = False
    #: The recorded activity this entry reflects on, if any.
    activity_id: int | None = None
    tags: tuple[str, ...] = ()
    created_at: str | None = None
    updated_at: str | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _tidy_tags(cls, value: object) -> object:
        if value is None:
            return ()
        if isinstance(value, str):
            return clean_tags(value.split(","))
        if isinstance(value, Iterable):
            return clean_tags(str(item) for item in value)
        return value

    @property
    def heading(self) -> str:
        """The title, or the first line of the body when there is none."""
        if self.title:
            return self.title
        first = self.body.strip().splitlines()[0]
        return first if len(first) <= 60 else first[:57].rstrip() + "..."

    @property
    def was_edited(self) -> bool:
        return bool(self.updated_at)

    def matches(self, needle: str) -> bool:
        """True when the text or a tag contains ``needle``."""
        text = needle.strip().lower()
        if not text:
            return True
        return (
            text in (self.title or "").lower()
            or text in self.body.lower()
            or any(text in tag for tag in self.tags)
        )


class SettingRecord(PulseModel):
    """One persisted preference. ``value`` is JSON-encoded in storage."""

    key: str = Field(min_length=1, max_length=80)
    value: str
    updated_at: str | None = None


class Exercise(PulseModel):
    """One movement in the catalogue, named once and reused.

    A plan's rows and a session's logged sets both point here, which is what
    makes "how has my squat gone" a question with an answer: two plans that
    happen to spell an exercise the same way are otherwise unrelated.
    """

    id: int | None = None
    name: str = Field(min_length=1, max_length=80)
    muscle_group: MuscleGroup = "full_body"
    #: What it needs, in the student's own words: "Dumbbells", "Pull-up bar".
    equipment: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=300)
    created_at: str | None = None


class ExerciseSet(PulseModel):
    """One set actually performed, inside one recorded session.

    Reps and weight are both optional: a bodyweight set has no weight, and a
    set held for time has no reps. Neither is filled with a zero, because a
    zero here would read as "lifted nothing", not as "not measured".
    """

    id: int | None = None
    activity_id: int | None = None
    exercise_id: int | None = None
    #: Kept beside the link so deleting a catalogue entry clears the link
    #: without erasing the record of having done the movement.
    exercise_name: str = Field(min_length=1, max_length=80)
    position: int = Field(default=0, ge=0, le=200)
    set_number: int = Field(default=1, ge=1, le=100)
    reps: int | None = Field(default=None, ge=0, le=1000)
    weight_kg: float | None = Field(default=None, ge=0, le=1000)
    notes: str | None = Field(default=None, max_length=200)
    created_at: str | None = None

    @property
    def volume_kg(self) -> float | None:
        """Weight moved in this set, or ``None`` when it cannot be worked out."""
        if self.weight_kg is None or self.reps is None:
            return None
        return self.weight_kg * self.reps

    @property
    def summary(self) -> str:
        """``8 x 20 kg``, ``8 reps`` or ``20 kg`` - whatever was recorded."""
        if self.reps is not None and self.weight_kg is not None:
            return f"{self.reps} x {self.weight_kg:g} kg"
        if self.reps is not None:
            return f"{self.reps} {'rep' if self.reps == 1 else 'reps'}"
        if self.weight_kg is not None:
            return f"{self.weight_kg:g} kg"
        return "recorded"


class XPEvent(PulseModel):
    """One experience award, for one thing that is in the database.

    ``rule`` names the rule that granted it and ``source_key`` names what it
    was granted for ("activity:14", "week:2026-W11"). The pair is unique in
    storage, so the same session can never pay out the same rule twice.
    """

    id: int | None = None
    occurred_on: date
    rule: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    points: int = Field(gt=0, le=10000)
    #: What it was for, in words, for the history list.
    detail: str = Field(default="", max_length=120)
    source_key: str = Field(min_length=1, max_length=60)
    #: The session this award belongs to, when it belongs to one. Deleting
    #: that session deletes the award with it.
    activity_id: int | None = None
    awarded_at: str | None = None


class LevelMilestone(PulseModel):
    """The day a level was first reached.

    The current level is worked out from the ledger rather than stored, so
    this is not a copy of it. It is a dated record: the student did reach that
    level on that day, and removing a session later does not unmake the day.
    """

    level: int = Field(ge=2, le=1000)
    reached_on: date
    total_xp: int = Field(ge=0)
    reached_at: str | None = None


QuestMetric = Literal[
    "sessions",
    "minutes",
    "active_days",
    "new_kinds",
    "manual",
]
QuestStatus = Literal["offered", "active", "completed", "declined"]


class Quest(PulseModel):
    """A challenge the student took on, or was offered and can turn down.

    ``metric`` says what counts towards it. Everything but ``manual`` is
    counted from the sessions recorded inside the quest's own window, so a
    quest cannot be completed by records that predate taking it on; a manual
    quest is completed by the student saying so, step by step, because "try a
    recreational sport" is not a number in the activities table.
    """

    id: int | None = None
    title: str = Field(min_length=1, max_length=80)
    detail: str = Field(default="", max_length=300)
    metric: QuestMetric = "manual"
    target: int = Field(default=1, ge=1, le=10000)
    #: Narrows a counted metric to one kind of activity. ``None`` counts all.
    activity_type: str | None = Field(default=None, max_length=30)
    status: QuestStatus = "offered"
    #: The suggestion this came from, when it was suggested rather than written.
    template: str | None = Field(default=None, max_length=40)
    xp_reward: int = Field(default=0, ge=0, le=1000)
    starts_on: date | None = None
    ends_on: date | None = None
    created_at: str | None = None
    accepted_at: str | None = None
    completed_at: str | None = None

    @model_validator(mode="after")
    def _window_runs_forwards(self) -> Self:
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("ends_on cannot be before starts_on")
        return self

    @property
    def is_counted(self) -> bool:
        """True when Pulse works the progress out rather than being told."""
        return self.metric != "manual"

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def is_complete(self) -> bool:
        return self.status == "completed"


class QuestStep(PulseModel):
    """One step the student recorded against a quest Pulse cannot count."""

    id: int | None = None
    quest_id: int | None = None
    recorded_on: date
    amount: int = Field(default=1, ge=1, le=1000)
    note: str | None = Field(default=None, max_length=200)
    created_at: str | None = None


FocusStatus = Literal["running", "finished", "stopped", "interrupted"]


class FocusSession(PulseModel):
    """One stretch of study, as it happened rather than as it was planned.

    ``planned_minutes`` is what the student set out to do; ``focus_seconds``
    is what the clock actually counted, which is smaller when a session was
    stopped early and never larger than the time that really passed. A session
    Pulse never saw end is marked ``interrupted`` and keeps the seconds it had
    reached, because a session that ran is a session that happened.
    """

    id: int | None = None
    occurred_on: date
    started_at: str
    ended_at: str | None = None
    planned_minutes: int = Field(default=25, ge=1, le=240)
    focus_seconds: int = Field(default=0, ge=0)
    break_seconds: int = Field(default=0, ge=0)
    subject: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=500)
    status: FocusStatus = "running"

    @property
    def is_running(self) -> bool:
        return self.status == "running"

    @property
    def focus_minutes(self) -> int:
        """Whole minutes of focus, rounded down - never rounded up."""
        return self.focus_seconds // 60

    @property
    def break_minutes(self) -> int:
        return self.break_seconds // 60

    @property
    def reached_the_plan(self) -> bool:
        return self.focus_seconds >= self.planned_minutes * 60


AssessmentKind = Literal["exam", "test", "coursework", "homework"]


class Assessment(PulseModel):
    """Something that falls due on one particular day.

    The timetable describes a normal week; this describes the days that are
    not normal - an examination, a test, a piece of coursework handed in.
    ``revision_target_minutes`` is the student's own plan for how much time to
    put in, not a figure Pulse works out: zero means they have not said.
    """

    id: int | None = None
    title: str = Field(min_length=1, max_length=80)
    subject: str | None = Field(default=None, max_length=60)
    kind: AssessmentKind = "exam"
    due_on: date
    start_time: time | None = None
    end_time: time | None = None
    location: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    revision_target_minutes: int = Field(default=0, ge=0, le=100000)
    is_done: bool = False
    created_at: str | None = None

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def _coerce_time(cls, value: Any) -> Any:
        if isinstance(value, str):
            return parse_hhmm(value) if value else None
        return value

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValueError("end_time must be later than start_time")
        return self

    @property
    def minutes(self) -> int:
        """How long it is timetabled for, when a time was given."""
        if not self.start_time or not self.end_time:
            return 0
        start = self.start_time.hour * 60 + self.start_time.minute
        end = self.end_time.hour * 60 + self.end_time.minute
        return end - start

    @property
    def time_range(self) -> str | None:
        if not self.start_time:
            return None
        if not self.end_time:
            return format_time(self.start_time)
        return f"{format_time(self.start_time)} - {format_time(self.end_time)}"

    @property
    def has_target(self) -> bool:
        return self.revision_target_minutes > 0


class CheckIn(PulseModel):
    """What the student said about one day, in their own rating.

    Every field is optional: a check-in with one answer is a check-in. The
    ratings are theirs - nothing here is measured, inferred or diagnosed, and
    there is deliberately no combined number, because a single "readiness
    score" built out of four self-reports would look medical and mean
    nothing.
    """

    id: int | None = None
    entry_date: date
    energy: int | None = Field(default=None, ge=1, le=5)
    sleep_quality: int | None = Field(default=None, ge=1, le=5)
    readiness: int | None = Field(default=None, ge=1, le=5)
    soreness: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=500)
    created_at: str | None = None
    updated_at: str | None = None

    @property
    def is_empty(self) -> bool:
        """True when nothing at all was said."""
        return not any(
            (
                self.energy,
                self.sleep_quality,
                self.readiness,
                self.soreness,
                (self.notes or "").strip(),
            )
        )

    @property
    def answered(self) -> int:
        """How many of the four ratings were given."""
        return sum(
            1
            for value in (self.energy, self.sleep_quality, self.readiness, self.soreness)
            if value is not None
        )
