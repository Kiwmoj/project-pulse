"""The movements and plans Pulse ships with.

A student opening the Strength Lab for the first time used to meet an empty
catalogue and a blank plan library, which is a poor way to start: the first
thing asked of them was to type in the name of every exercise they might
ever do. So Pulse now arrives with a library.

Three things are deliberately true of it.

**It does not claim to be every exercise there is.** There is no such list,
and a catalogue announcing itself as complete would be the one untrue thing
in an application that counts everything else honestly. This is a broad,
ordinary set - the movements a school gym, a park and a bedroom floor
actually offer - and the student adds their own beside it.

**It becomes theirs.** The library is written into their database on the
first run, not held apart as something read-only. Every entry can be
renamed, re-grouped, given notes or deleted, and nothing here overwrites a
change they have made: installing again adds only the names that are
missing.

**Nothing in it is a prescription.** A plan is a list of movements with
sets and reps written in, offered as a starting point. Pulse does not know
the student's body, and none of these is a recommendation to train through
pain, to train more, or to train at all on a given day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from pulse.core.logging_setup import get_logger

if TYPE_CHECKING:  # pragma: no cover - import cycle at runtime only
    from pulse.data.context import DataContext

logger = get_logger(__name__)

#: Raised when the shipped library changes in a way worth re-offering.
LIBRARY_VERSION: Final[int] = 1


@dataclass(frozen=True, slots=True)
class LibraryExercise:
    """One movement in the shipped catalogue."""

    name: str
    muscle_group: str
    equipment: str


@dataclass(frozen=True, slots=True)
class LibraryStep:
    """One line of a shipped plan: a movement and how much of it."""

    name: str
    sets: int | None = None
    reps: str | None = None
    rest_seconds: int | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryPlan:
    """A shipped plan: a header and the movements it is made of."""

    name: str
    focus: str
    planned_minutes: int
    notes: str
    steps: tuple[LibraryStep, ...] = field(default_factory=tuple)


_BODYWEIGHT = "Bodyweight"
_DUMBBELLS = "Dumbbells"
_BARBELL = "Barbell"
_KETTLEBELL = "Kettlebell"
_MACHINE = "Machine"
_CABLE = "Cable machine"
_BAND = "Resistance band"
_BAR = "Pull-up bar"
_BENCH = "Bench"
_MAT = "Mat"
_BALL = "Medicine ball"
_ROLLER = "Foam roller"
_ROPE = "Skipping rope"

PUSH: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "push", equipment)
    for name, equipment in (
        ("Push-up", _BODYWEIGHT),
        ("Knee push-up", _BODYWEIGHT),
        ("Incline push-up", _BENCH),
        ("Decline push-up", _BENCH),
        ("Diamond push-up", _BODYWEIGHT),
        ("Wide push-up", _BODYWEIGHT),
        ("Archer push-up", _BODYWEIGHT),
        ("Pike push-up", _BODYWEIGHT),
        ("Hindu push-up", _BODYWEIGHT),
        ("Clap push-up", _BODYWEIGHT),
        ("Bench press", _BARBELL),
        ("Incline bench press", _BARBELL),
        ("Decline bench press", _BARBELL),
        ("Close-grip bench press", _BARBELL),
        ("Dumbbell bench press", _DUMBBELLS),
        ("Incline dumbbell press", _DUMBBELLS),
        ("Dumbbell floor press", _DUMBBELLS),
        ("Dumbbell fly", _DUMBBELLS),
        ("Incline dumbbell fly", _DUMBBELLS),
        ("Cable fly", _CABLE),
        ("Cable crossover", _CABLE),
        ("Machine chest press", _MACHINE),
        ("Pec deck", _MACHINE),
        ("Dumbbell pullover", _DUMBBELLS),
        ("Overhead press", _BARBELL),
        ("Seated dumbbell press", _DUMBBELLS),
        ("Arnold press", _DUMBBELLS),
        ("Push press", _BARBELL),
        ("Landmine press", _BARBELL),
        ("Single-arm dumbbell press", _DUMBBELLS),
        ("Lateral raise", _DUMBBELLS),
        ("Cable lateral raise", _CABLE),
        ("Front raise", _DUMBBELLS),
        ("Band shoulder press", _BAND),
        ("Triceps dip", _BODYWEIGHT),
        ("Bench dip", _BENCH),
        ("Ring dip", "Rings"),
        ("Skull crusher", _BARBELL),
        ("Overhead triceps extension", _DUMBBELLS),
        ("Triceps pushdown", _CABLE),
        ("Rope pushdown", _CABLE),
        ("Triceps kickback", _DUMBBELLS),
        ("Wall handstand hold", _BODYWEIGHT),
        ("Wall handstand push-up", _BODYWEIGHT),
    )
)

PULL: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "pull", equipment)
    for name, equipment in (
        ("Pull-up", _BAR),
        ("Chin-up", _BAR),
        ("Neutral-grip pull-up", _BAR),
        ("Assisted pull-up", _BAND),
        ("Negative pull-up", _BAR),
        ("Scapular pull-up", _BAR),
        ("Dead hang", _BAR),
        ("Lat pulldown", _CABLE),
        ("Close-grip pulldown", _CABLE),
        ("Straight-arm pulldown", _CABLE),
        ("Barbell row", _BARBELL),
        ("Pendlay row", _BARBELL),
        ("Dumbbell row", _DUMBBELLS),
        ("Chest-supported row", _BENCH),
        ("Seated cable row", _CABLE),
        ("Single-arm cable row", _CABLE),
        ("Inverted row", _BAR),
        ("Ring row", "Rings"),
        ("T-bar row", _BARBELL),
        ("Band row", _BAND),
        ("Face pull", _CABLE),
        ("Rear delt fly", _DUMBBELLS),
        ("Band pull-apart", _BAND),
        ("Shrug", _BARBELL),
        ("Dumbbell shrug", _DUMBBELLS),
        ("Deadlift", _BARBELL),
        ("Rack pull", _BARBELL),
        ("Biceps curl", _BARBELL),
        ("Dumbbell curl", _DUMBBELLS),
        ("Hammer curl", _DUMBBELLS),
        ("Incline curl", _DUMBBELLS),
        ("Preacher curl", _BENCH),
        ("Concentration curl", _DUMBBELLS),
        ("Cable curl", _CABLE),
        ("Reverse curl", _BARBELL),
        ("Zottman curl", _DUMBBELLS),
        ("Band curl", _BAND),
    )
)

LEGS: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "legs", equipment)
    for name, equipment in (
        ("Back squat", _BARBELL),
        ("Front squat", _BARBELL),
        ("Goblet squat", _KETTLEBELL),
        ("Box squat", _BARBELL),
        ("Overhead squat", _BARBELL),
        ("Air squat", _BODYWEIGHT),
        ("Split squat", _BODYWEIGHT),
        ("Bulgarian split squat", _DUMBBELLS),
        ("Pistol squat", _BODYWEIGHT),
        ("Cossack squat", _BODYWEIGHT),
        ("Wall sit", _BODYWEIGHT),
        ("Lunge", _BODYWEIGHT),
        ("Walking lunge", _DUMBBELLS),
        ("Reverse lunge", _BODYWEIGHT),
        ("Lateral lunge", _BODYWEIGHT),
        ("Curtsy lunge", _BODYWEIGHT),
        ("Step-up", _BENCH),
        ("Lateral step-up", _BENCH),
        ("Romanian deadlift", _BARBELL),
        ("Single-leg Romanian deadlift", _DUMBBELLS),
        ("Sumo deadlift", _BARBELL),
        ("Trap bar deadlift", _BARBELL),
        ("Good morning", _BARBELL),
        ("Hip thrust", _BARBELL),
        ("Single-leg hip thrust", _BODYWEIGHT),
        ("Glute bridge", _BODYWEIGHT),
        ("Single-leg glute bridge", _BODYWEIGHT),
        ("Frog pump", _BODYWEIGHT),
        ("Leg press", _MACHINE),
        ("Hack squat", _MACHINE),
        ("Leg extension", _MACHINE),
        ("Lying leg curl", _MACHINE),
        ("Seated leg curl", _MACHINE),
        ("Nordic curl", _BODYWEIGHT),
        ("Calf raise", _BODYWEIGHT),
        ("Seated calf raise", _MACHINE),
        ("Single-leg calf raise", _BODYWEIGHT),
        ("Jump squat", _BODYWEIGHT),
        ("Box jump", "Box"),
        ("Broad jump", _BODYWEIGHT),
        ("Skater jump", _BODYWEIGHT),
        ("Banded lateral walk", _BAND),
        ("Monster walk", _BAND),
        ("Donkey kick", _MAT),
        ("Fire hydrant", _MAT),
        ("Sled push", "Sled"),
        ("Sled drag", "Sled"),
    )
)

CORE: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "core", equipment)
    for name, equipment in (
        ("Plank", _MAT),
        ("Side plank", _MAT),
        ("Plank shoulder tap", _MAT),
        ("Plank up-down", _MAT),
        ("Copenhagen plank", _BENCH),
        ("Hollow hold", _MAT),
        ("Hollow rock", _MAT),
        ("Dead bug", _MAT),
        ("Bird dog", _MAT),
        ("Crunch", _MAT),
        ("Bicycle crunch", _MAT),
        ("Reverse crunch", _MAT),
        ("Sit-up", _MAT),
        ("V-up", _MAT),
        ("Toe touch", _MAT),
        ("Lying leg raise", _MAT),
        ("Hanging leg raise", _BAR),
        ("Hanging knee raise", _BAR),
        ("Flutter kick", _MAT),
        ("Scissor kick", _MAT),
        ("Russian twist", _BALL),
        ("Pallof press", _CABLE),
        ("Cable woodchop", _CABLE),
        ("Landmine twist", _BARBELL),
        ("Ab wheel rollout", "Ab wheel"),
        ("Stir the pot", "Stability ball"),
        ("Mountain climber", _MAT),
        ("Heel tap", _MAT),
        ("Side bend", _DUMBBELLS),
        ("L-sit", _BODYWEIGHT),
        ("Dragon flag", _BENCH),
        ("Windshield wiper", _MAT),
    )
)

FULL_BODY: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "full_body", equipment)
    for name, equipment in (
        ("Burpee", _BODYWEIGHT),
        ("Half burpee", _BODYWEIGHT),
        ("Burpee broad jump", _BODYWEIGHT),
        ("Thruster", _DUMBBELLS),
        ("Clean and press", _BARBELL),
        ("Power clean", _BARBELL),
        ("Hang clean", _BARBELL),
        ("Clean and jerk", _BARBELL),
        ("Snatch", _BARBELL),
        ("Dumbbell snatch", _DUMBBELLS),
        ("Kettlebell swing", _KETTLEBELL),
        ("Single-arm kettlebell swing", _KETTLEBELL),
        ("Kettlebell clean", _KETTLEBELL),
        ("Kettlebell snatch", _KETTLEBELL),
        ("Turkish get-up", _KETTLEBELL),
        ("Devil press", _DUMBBELLS),
        ("Man maker", _DUMBBELLS),
        ("Renegade row", _DUMBBELLS),
        ("Bear crawl", _BODYWEIGHT),
        ("Crab walk", _BODYWEIGHT),
        ("Inchworm", _BODYWEIGHT),
        ("Farmer carry", _DUMBBELLS),
        ("Suitcase carry", _KETTLEBELL),
        ("Overhead carry", _KETTLEBELL),
        ("Wall ball", _BALL),
        ("Medicine ball slam", _BALL),
        ("Rotational ball throw", _BALL),
        ("Battle ropes", "Battle ropes"),
        ("Tyre flip", "Tyre"),
    )
)

CARDIO: Final[tuple[LibraryExercise, ...]] = tuple(
    LibraryExercise(name, "cardio", equipment)
    for name, equipment in (
        ("Easy run", "Trainers"),
        ("Tempo run", "Trainers"),
        ("Interval run", "Trainers"),
        ("Long run", "Trainers"),
        ("Fartlek run", "Trainers"),
        ("Hill sprint", "Trainers"),
        ("Track sprint", "Trainers"),
        ("Shuttle run", "Trainers"),
        ("Stair sprint", "Stairs"),
        ("Brisk walk", "Trainers"),
        ("Hike", "Trainers"),
        ("Treadmill run", "Treadmill"),
        ("Treadmill walk", "Treadmill"),
        ("Incline treadmill walk", "Treadmill"),
        ("Treadmill intervals", "Treadmill"),
        ("Jump rope", _ROPE),
        ("Double under", _ROPE),
        ("High knees", _BODYWEIGHT),
        ("Jumping jack", _BODYWEIGHT),
        ("Cycling", "Bike"),
        ("Stationary bike", "Exercise bike"),
        ("Assault bike", "Air bike"),
        ("Rowing machine", "Rower"),
        ("Row intervals", "Rower"),
        ("Ski erg", "Ski erg"),
        ("Stair climber", _MACHINE),
        ("Elliptical", _MACHINE),
        ("Swimming", "Pool"),
        ("Swim intervals", "Pool"),
        ("Shadow boxing", _BODYWEIGHT),
        ("Boxing rounds", "Punch bag"),
    )
)

MOBILITY: Final[tuple[LibraryExercise, ...]] = (
    LibraryExercise("Cat-cow", "core", _MAT),
    LibraryExercise("Child's pose", "core", _MAT),
    LibraryExercise("Downward dog", "full_body", _MAT),
    LibraryExercise("World's greatest stretch", "full_body", _MAT),
    LibraryExercise("Deep squat hold", "legs", _BODYWEIGHT),
    LibraryExercise("Hip flexor stretch", "legs", _MAT),
    LibraryExercise("90/90 hip switch", "legs", _MAT),
    LibraryExercise("Pigeon stretch", "legs", _MAT),
    LibraryExercise("Hamstring stretch", "legs", _MAT),
    LibraryExercise("Standing quad stretch", "legs", _BODYWEIGHT),
    LibraryExercise("Calf stretch", "legs", _BODYWEIGHT),
    LibraryExercise("Ankle rock", "legs", _BODYWEIGHT),
    LibraryExercise("Couch stretch", "legs", _MAT),
    LibraryExercise("Butterfly stretch", "legs", _MAT),
    LibraryExercise("Glute stretch", "legs", _MAT),
    LibraryExercise("Leg swing", "legs", _BODYWEIGHT),
    LibraryExercise("Seated forward fold", "core", _MAT),
    LibraryExercise("Spinal twist", "core", _MAT),
    LibraryExercise("Thoracic rotation", "pull", _MAT),
    LibraryExercise("Thread the needle", "pull", _MAT),
    LibraryExercise("Scapular wall slide", "pull", _BODYWEIGHT),
    LibraryExercise("Doorway chest stretch", "push", _BODYWEIGHT),
    LibraryExercise("Band shoulder dislocate", "push", _BAND),
    LibraryExercise("Arm circle", "push", _BODYWEIGHT),
    LibraryExercise("Wrist circle", "push", _BODYWEIGHT),
    LibraryExercise("Neck rotation", "pull", _BODYWEIGHT),
    LibraryExercise("Foam roll quads", "legs", _ROLLER),
    LibraryExercise("Foam roll back", "pull", _ROLLER),
    LibraryExercise("Foam roll calves", "legs", _ROLLER),
)

#: Every shipped movement, in the order the catalogue is written in.
EXERCISES: Final[tuple[LibraryExercise, ...]] = (
    PUSH + PULL + LEGS + CORE + FULL_BODY + CARDIO + MOBILITY
)


def _steps(*rows: tuple[str, int | None, str | None, int | None]) -> tuple[LibraryStep, ...]:
    return tuple(
        LibraryStep(name=name, sets=sets, reps=reps, rest_seconds=rest)
        for name, sets, reps, rest in rows
    )


PLANS: Final[tuple[LibraryPlan, ...]] = (
    LibraryPlan(
        "First session back",
        "general",
        25,
        "Short and easy on purpose. The point is to start, not to prove anything.",
        _steps(
            ("Brisk walk", None, "5 min", None),
            ("Air squat", 2, "10", 60),
            ("Knee push-up", 2, "8", 60),
            ("Glute bridge", 2, "12", 60),
            ("Plank", 2, "20 s", 60),
            ("Child's pose", 1, "60 s", None),
        ),
    ),
    LibraryPlan(
        "Full body, no equipment",
        "strength",
        30,
        "Nothing but the floor. Rest longer if you need to.",
        _steps(
            ("Air squat", 3, "15", 60),
            ("Push-up", 3, "8-12", 60),
            ("Reverse lunge", 3, "10 each side", 60),
            ("Inverted row", 3, "8", 60),
            ("Plank", 3, "30 s", 45),
            ("Mountain climber", 3, "30 s", 45),
        ),
    ),
    LibraryPlan(
        "Full body with dumbbells",
        "strength",
        40,
        "One pair of dumbbells covers all of this.",
        _steps(
            ("Goblet squat", 3, "10", 90),
            ("Dumbbell bench press", 3, "10", 90),
            ("Dumbbell row", 3, "10 each side", 90),
            ("Romanian deadlift", 3, "10", 90),
            ("Seated dumbbell press", 3, "10", 90),
            ("Farmer carry", 3, "30 m", 60),
        ),
    ),
    LibraryPlan(
        "Upper body push",
        "strength",
        45,
        "Chest, shoulders and triceps.",
        _steps(
            ("Bench press", 4, "6-8", 150),
            ("Incline dumbbell press", 3, "8-10", 120),
            ("Overhead press", 3, "8", 120),
            ("Lateral raise", 3, "12-15", 60),
            ("Triceps pushdown", 3, "12", 60),
            ("Bench dip", 2, "to failure", 60),
        ),
    ),
    LibraryPlan(
        "Upper body pull",
        "strength",
        45,
        "Back and biceps.",
        _steps(
            ("Pull-up", 4, "max", 150),
            ("Barbell row", 3, "8", 120),
            ("Seated cable row", 3, "10", 90),
            ("Face pull", 3, "15", 60),
            ("Dumbbell curl", 3, "10 each side", 60),
            ("Hammer curl", 2, "12", 60),
        ),
    ),
    LibraryPlan(
        "Leg day",
        "strength",
        50,
        "Heaviest work first, while you are freshest.",
        _steps(
            ("Back squat", 4, "5-8", 180),
            ("Romanian deadlift", 3, "8", 150),
            ("Bulgarian split squat", 3, "10 each side", 90),
            ("Lying leg curl", 3, "12", 60),
            ("Calf raise", 4, "15", 45),
        ),
    ),
    LibraryPlan(
        "Glutes and hamstrings",
        "strength",
        40,
        "",
        _steps(
            ("Hip thrust", 4, "10", 120),
            ("Romanian deadlift", 3, "10", 120),
            ("Walking lunge", 3, "12 each side", 90),
            ("Single-leg glute bridge", 3, "12 each side", 60),
            ("Banded lateral walk", 3, "20 steps", 45),
        ),
    ),
    LibraryPlan(
        "Core circuit",
        "strength",
        20,
        "Three times round, 60 seconds between rounds.",
        _steps(
            ("Plank", 3, "45 s", 20),
            ("Dead bug", 3, "10 each side", 20),
            ("Hollow hold", 3, "30 s", 20),
            ("Russian twist", 3, "20", 20),
            ("Side plank", 3, "30 s each side", 60),
        ),
    ),
    LibraryPlan(
        "Beginner strength",
        "strength",
        35,
        "Five movements, twice a week. Add a little weight when all the sets feel easy.",
        _steps(
            ("Goblet squat", 3, "8", 120),
            ("Push-up", 3, "8", 90),
            ("Dumbbell row", 3, "8 each side", 90),
            ("Glute bridge", 3, "12", 60),
            ("Plank", 3, "30 s", 60),
        ),
    ),
    LibraryPlan(
        "Kettlebell complex",
        "strength",
        25,
        "One bell, no rest inside a round, 90 seconds between rounds.",
        _steps(
            ("Kettlebell swing", 4, "15", 0),
            ("Goblet squat", 4, "10", 0),
            ("Kettlebell clean", 4, "6 each side", 0),
            ("Suitcase carry", 4, "30 m", 90),
        ),
    ),
    LibraryPlan(
        "Bodyweight ladder",
        "strength",
        30,
        "Ten reps down to one, dropping a rep each round.",
        _steps(
            ("Push-up", 10, "10 down to 1", 0),
            ("Air squat", 10, "10 down to 1", 0),
            ("Sit-up", 10, "10 down to 1", 60),
        ),
    ),
    LibraryPlan(
        "Pull-up progression",
        "strength",
        25,
        "For a first pull-up, or a better one. Quality over count.",
        _steps(
            ("Dead hang", 3, "20 s", 90),
            ("Scapular pull-up", 3, "8", 90),
            ("Negative pull-up", 4, "3", 120),
            ("Inverted row", 3, "10", 90),
            ("Band curl", 2, "12", 60),
        ),
    ),
    LibraryPlan(
        "Push-up progression",
        "strength",
        20,
        "Work at the hardest version you can do cleanly, not the hardest you can finish.",
        _steps(
            ("Incline push-up", 3, "10", 90),
            ("Knee push-up", 3, "8", 90),
            ("Push-up", 3, "5", 120),
            ("Plank", 3, "30 s", 60),
        ),
    ),
    LibraryPlan(
        "20-minute conditioning",
        "cardio",
        20,
        "As many rounds as you manage in twenty minutes. Stop when form goes.",
        _steps(
            ("Burpee", None, "10", None),
            ("Kettlebell swing", None, "15", None),
            ("Air squat", None, "20", None),
            ("Mountain climber", None, "30 s", None),
        ),
    ),
    LibraryPlan(
        "Easy run",
        "cardio",
        30,
        "Conversational pace the whole way.",
        _steps(
            ("Leg swing", 1, "10 each side", None),
            ("Easy run", 1, "25 min", None),
            ("Hamstring stretch", 1, "60 s each side", None),
        ),
    ),
    LibraryPlan(
        "Interval run",
        "cardio",
        30,
        "Hard efforts with real rest between them.",
        _steps(
            ("Brisk walk", 1, "5 min", None),
            ("Interval run", 8, "400 m", 120),
            ("Brisk walk", 1, "5 min", None),
        ),
    ),
    LibraryPlan(
        "Hill repeats",
        "cardio",
        35,
        "Walk back down - that is the rest.",
        _steps(
            ("Easy run", 1, "10 min", None),
            ("Hill sprint", 8, "45 s", 120),
            ("Easy run", 1, "8 min", None),
        ),
    ),
    LibraryPlan(
        "Treadmill intervals",
        "cardio",
        25,
        "",
        _steps(
            ("Treadmill walk", 1, "5 min", None),
            ("Treadmill intervals", 10, "1 min hard", 60),
            ("Treadmill walk", 1, "5 min", None),
        ),
    ),
    LibraryPlan(
        "Rowing intervals",
        "cardio",
        25,
        "",
        _steps(
            ("Rowing machine", 1, "5 min easy", None),
            ("Row intervals", 8, "250 m", 90),
            ("Rowing machine", 1, "5 min easy", None),
        ),
    ),
    LibraryPlan(
        "Skipping circuit",
        "cardio",
        15,
        "Short, and harder than it sounds.",
        _steps(
            ("Jump rope", 5, "60 s", 60),
            ("High knees", 5, "30 s", 30),
            ("Jumping jack", 5, "30 s", 30),
        ),
    ),
    LibraryPlan(
        "Sport warm-up",
        "general",
        12,
        "Before a match or a session, not instead of one.",
        _steps(
            ("Jumping jack", 1, "60 s", None),
            ("Leg swing", 1, "10 each side", None),
            ("World's greatest stretch", 1, "5 each side", None),
            ("Air squat", 1, "15", None),
            ("Shuttle run", 4, "20 m", 30),
        ),
    ),
    LibraryPlan(
        "Morning mobility",
        "mobility",
        15,
        "Slow, and nowhere near your limit.",
        _steps(
            ("Cat-cow", 1, "10", None),
            ("World's greatest stretch", 1, "5 each side", None),
            ("90/90 hip switch", 1, "10", None),
            ("Thoracic rotation", 1, "8 each side", None),
            ("Deep squat hold", 1, "60 s", None),
        ),
    ),
    LibraryPlan(
        "Hips and ankles",
        "mobility",
        15,
        "For anyone who sits down all day, which is most of us.",
        _steps(
            ("Hip flexor stretch", 1, "60 s each side", None),
            ("Pigeon stretch", 1, "60 s each side", None),
            ("Ankle rock", 1, "15 each side", None),
            ("Couch stretch", 1, "45 s each side", None),
            ("Deep squat hold", 1, "60 s", None),
        ),
    ),
    LibraryPlan(
        "Post-session stretch",
        "recovery",
        12,
        "Straight after training, while you are still warm.",
        _steps(
            ("Hamstring stretch", 1, "45 s each side", None),
            ("Standing quad stretch", 1, "45 s each side", None),
            ("Calf stretch", 1, "45 s each side", None),
            ("Doorway chest stretch", 1, "45 s each side", None),
            ("Child's pose", 1, "90 s", None),
        ),
    ),
    LibraryPlan(
        "Rest day walk",
        "recovery",
        30,
        "A rest day is not a wasted one. This is all it has to be.",
        _steps(
            ("Brisk walk", 1, "30 min", None),
        ),
    ),
    LibraryPlan(
        "Desk reset",
        "mobility",
        10,
        "Between revision sessions.",
        _steps(
            ("Neck rotation", 1, "10 each way", None),
            ("Scapular wall slide", 1, "10", None),
            ("Thread the needle", 1, "8 each side", None),
            ("Hip flexor stretch", 1, "45 s each side", None),
            ("Spinal twist", 1, "45 s each side", None),
        ),
    ),
)


# --------------------------------------------------------------- installing


@dataclass(frozen=True, slots=True)
class LibraryInstall:
    """What installing the library actually added."""

    exercises_added: int
    plans_added: int
    exercises_skipped: int
    plans_skipped: int

    @property
    def added_anything(self) -> bool:
        return bool(self.exercises_added or self.plans_added)

    @property
    def summary(self) -> str:
        if not self.added_anything:
            return "Everything in the starter library was already here."
        parts = []
        if self.exercises_added:
            parts.append(
                f"{self.exercises_added} movement"
                f"{'' if self.exercises_added == 1 else 's'}"
            )
        if self.plans_added:
            parts.append(f"{self.plans_added} plan{'' if self.plans_added == 1 else 's'}")
        skipped = self.exercises_skipped + self.plans_skipped
        tail = f", and left the {skipped} you already had alone" if skipped else ""
        return f"Added {' and '.join(parts)}{tail}."


def install_library(data: "DataContext") -> LibraryInstall:
    """Write the shipped library into ``data``, keeping what is already there.

    Nothing is overwritten and nothing is renamed. A name that already
    exists - because the student wrote it themselves, or because they
    changed one of these - is left exactly as it is, so installing twice
    adds nothing the second time and a student's own catalogue survives an
    update that adds new movements to this file.
    """
    from pulse.data.models import Exercise, Workout, WorkoutExercise

    existing_exercises = {
        exercise.name.casefold(): exercise for exercise in data.exercises.list_all()
    }
    exercises_added = 0
    exercises_skipped = 0

    with data.db.transaction():
        for entry in EXERCISES:
            key = entry.name.casefold()
            if key in existing_exercises:
                exercises_skipped += 1
                continue
            stored = data.exercises.add(
                Exercise(
                    name=entry.name,
                    muscle_group=entry.muscle_group,  # type: ignore[arg-type]
                    equipment=entry.equipment,
                )
            )
            existing_exercises[key] = stored
            exercises_added += 1

        existing_plans = {plan.name.casefold() for plan in data.workouts.list_all()}
        plans_added = 0
        plans_skipped = 0
        for plan in PLANS:
            if plan.name.casefold() in existing_plans:
                plans_skipped += 1
                continue
            stored_plan = data.workouts.add(
                Workout(
                    name=plan.name,
                    focus=plan.focus,  # type: ignore[arg-type]
                    planned_minutes=plan.planned_minutes,
                    notes=plan.notes or None,
                )
            )
            rows = []
            for position, step in enumerate(plan.steps):
                catalogue = existing_exercises.get(step.name.casefold())
                rows.append(
                    WorkoutExercise(
                        workout_id=stored_plan.id,
                        position=position,
                        name=step.name,
                        sets=step.sets,
                        reps=step.reps,
                        rest_seconds=step.rest_seconds,
                        notes=step.notes,
                        # The plan points at the catalogue entry rather than
                        # merely spelling it the same way, which is what lets
                        # "how has my squat gone" have an answer.
                        exercise_id=catalogue.id if catalogue else None,
                    )
                )
            data.workout_exercises.replace_for_workout(stored_plan.id, rows)
            plans_added += 1

    logger.info(
        "Starter library installed: %s movements and %s plans added, %s skipped",
        exercises_added,
        plans_added,
        exercises_skipped + plans_skipped,
    )
    return LibraryInstall(
        exercises_added=exercises_added,
        plans_added=plans_added,
        exercises_skipped=exercises_skipped,
        plans_skipped=plans_skipped,
    )


def ensure_library(data: "DataContext") -> LibraryInstall | None:
    """Install the library on a database that has never been offered it.

    Only on an empty one. A student who has built a catalogue of their own -
    or deliberately cleared one - does not want 249 movements appearing in
    it because they updated Pulse, so an existing library is left alone and
    the offer moves to a button they can press themselves.

    Returns what was installed, or ``None`` when nothing was.
    """
    from pulse.services.settings_service import SettingKeys

    stored = data.settings.get(SettingKeys.LIBRARY, 0)
    if isinstance(stored, int) and stored >= LIBRARY_VERSION:
        return None

    if data.db.row_count("exercises") or data.db.row_count("workouts"):
        # Theirs, not ours. Record that we have asked the question so it is
        # not asked again at every start.
        data.settings.set(SettingKeys.LIBRARY, LIBRARY_VERSION)
        return None

    installed = install_library(data)
    data.settings.set(SettingKeys.LIBRARY, LIBRARY_VERSION)
    return installed
