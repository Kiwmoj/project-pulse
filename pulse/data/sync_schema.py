"""Which local tables sync, and how their references travel.

The hard part of syncing this schema is not the network. It is that rows point
at each other by local row id: ``exercise_sets.activity_id`` is 47 on this
computer and 12 on the school one. Sending 47 would attach a set to whatever
activity happened to be 47 over there, which is worse than not syncing at all.

So every reference travels as the *uuid* of the row it points at, and is turned
back into a local id when it arrives. :data:`SYNC_TABLES` declares those
references, and :data:`APPLY_ORDER` lists the kinds in an order where a row's
references always exist before it does.

Two tables are deliberately left out:

* ``user_settings`` holds the window position and the chosen theme. Those
  belong to the computer, not the student; copying them would move one
  machine's window onto another machine's screen.
* ``level_milestones`` is derived from the XP ledger, which does sync, so it
  rebuilds rather than travelling.

Each table also names the model that reads it. SQLite is more permissive than
the models are - ``activities.activity_type`` has no CHECK constraint, while
:class:`~pulse.data.models.Activity` restricts it to a known list - so a record
from a *newer* PULSE can be stored happily and then refuse to be read back.
:data:`SYNC_TABLES` carries the model so the sync boundary can check an arriving
record against it before storing anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pulse.data.models import (
    Achievement,
    Activity,
    Assessment,
    CheckIn,
    Exercise,
    ExerciseSet,
    FocusSession,
    JournalEntry,
    PulseModel,
    Quest,
    QuestStep,
    SchoolScheduleEntry,
    UserProfile,
    Workout,
    WorkoutExercise,
    XPEvent,
)


@dataclass(frozen=True, slots=True)
class SyncTable:
    """One local table that syncs, and what its columns mean elsewhere."""

    kind: str
    """The name this record travels under. Shared with the server."""

    table: str
    """The local table."""

    references: dict[str, str] = field(default_factory=dict)
    """Column -> the kind it points at. Sent as that row's uuid."""

    local_only: tuple[str, ...] = ()
    """Columns never sent: they mean something only on this computer."""

    model: type[PulseModel] | None = None
    """The model that reads this table, used to check arriving records.

    ``None`` only for ``journal_tags``, which has no model: its two columns are
    read as raw rows, so there is nothing a model could add.
    """

    @property
    def uuid_column(self) -> str:
        return "sync_uuid"

    @property
    def changed_column(self) -> str:
        return "sync_updated_at"


SYNC_TABLES: tuple[SyncTable, ...] = (
    SyncTable(kind="profile", table="user_profiles", model=UserProfile),
    SyncTable(kind="exercise", table="exercises", model=Exercise),
    SyncTable(kind="workout", table="workouts", model=Workout),
    SyncTable(
        kind="workout_exercise",
        table="workout_exercises",
        references={"workout_id": "workout", "exercise_id": "exercise"},
        model=WorkoutExercise,
    ),
    SyncTable(
        kind="activity",
        table="activities",
        references={"workout_id": "workout"},
        model=Activity,
    ),
    SyncTable(
        kind="exercise_set",
        table="exercise_sets",
        references={"activity_id": "activity", "exercise_id": "exercise"},
        model=ExerciseSet,
    ),
    SyncTable(kind="schedule_block", table="school_schedule", model=SchoolScheduleEntry),
    SyncTable(kind="assessment", table="assessments", model=Assessment),
    SyncTable(kind="focus_session", table="focus_sessions", model=FocusSession),
    SyncTable(kind="checkin", table="checkins", model=CheckIn),
    SyncTable(
        kind="journal_entry",
        table="journal_entries",
        references={"activity_id": "activity"},
        model=JournalEntry,
    ),
    SyncTable(
        kind="journal_tag",
        table="journal_tags",
        references={"entry_id": "journal_entry"},
    ),
    SyncTable(kind="quest", table="quests", model=Quest),
    SyncTable(
        kind="quest_progress",
        table="quest_progress",
        references={"quest_id": "quest"},
        model=QuestStep,
    ),
    SyncTable(
        kind="xp_event",
        table="xp_events",
        references={"activity_id": "activity"},
        model=XPEvent,
    ),
    SyncTable(kind="achievement", table="achievements", model=Achievement),
)

BY_KIND: dict[str, SyncTable] = {spec.kind: spec for spec in SYNC_TABLES}
BY_TABLE: dict[str, SyncTable] = {spec.table: spec for spec in SYNC_TABLES}

SYNCED_TABLES: tuple[str, ...] = tuple(spec.table for spec in SYNC_TABLES)
SYNCED_KINDS: tuple[str, ...] = tuple(spec.kind for spec in SYNC_TABLES)

# Tables left out of syncing on purpose, with the reason, so a future reader
# does not "fix" the omission. Checked by the tests against the real schema.
NOT_SYNCED: dict[str, str] = {
    "user_settings": "window position and theme belong to the computer",
    "level_milestones": "derived from the XP ledger, which does sync",
    "schema_migrations": "describes this database, not the student",
}


def _ordered_kinds() -> tuple[str, ...]:
    """Kinds in an order where every reference is applied before its referrer."""
    order: list[str] = []
    remaining = {spec.kind: set(spec.references.values()) for spec in SYNC_TABLES}
    while remaining:
        ready = sorted(k for k, needs in remaining.items() if not (needs - set(order)))
        if not ready:
            raise RuntimeError(
                f"Sync tables reference each other in a loop: {sorted(remaining)}"
            )
        order.extend(ready)
        for kind in ready:
            del remaining[kind]
    return tuple(order)


APPLY_ORDER: tuple[str, ...] = _ordered_kinds()
