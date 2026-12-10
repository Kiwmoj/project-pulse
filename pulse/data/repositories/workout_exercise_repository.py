"""Storage for the exercises inside a training plan."""

from __future__ import annotations

from typing import Sequence

from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.models import WorkoutExercise
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class WorkoutExerciseRepository(BaseRepository):
    """Reads and writes the exercise rows that make up a plan.

    Order matters in a workout, so every row carries its ``position`` and
    every read returns them in it.
    """

    table = "workout_exercises"

    # ------------------------------------------------------------------ reads

    def get(self, exercise_id: int) -> WorkoutExercise | None:
        row = self._row_by_id(exercise_id)
        return WorkoutExercise.from_row(row) if row is not None else None

    def list_for_workout(self, workout_id: int) -> list[WorkoutExercise]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE workout_id = ? "  # noqa: S608
            "ORDER BY position, id",
            (workout_id,),
        )
        return [WorkoutExercise.from_row(row) for row in rows]

    def by_workout(self) -> dict[int, list[WorkoutExercise]]:
        """Every exercise, grouped by the plan it belongs to.

        The library page draws every plan at once, so it reads all of them in
        one query rather than one query per plan.
        """
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY workout_id, position, id"  # noqa: S608
        )
        grouped: dict[int, list[WorkoutExercise]] = {}
        for row in rows:
            exercise = WorkoutExercise.from_row(row)
            if exercise.workout_id is None:  # pragma: no cover - column is NOT NULL
                continue
            grouped.setdefault(exercise.workout_id, []).append(exercise)
        return grouped

    def count_for_workout(self, workout_id: int) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE workout_id = ?",  # noqa: S608
                (workout_id,),
                default=0,
            )
            or 0
        )

    # ----------------------------------------------------------------- writes

    def add(self, exercise: WorkoutExercise) -> WorkoutExercise:
        """Store one exercise. ``workout_id`` must already be set."""
        if exercise.workout_id is None:
            raise RecordNotFoundError(
                "An exercise cannot be saved without the plan it belongs to.",
                detail="exercise.workout_id is None",
            )
        with self.db.transaction():
            new_id = self.db.insert(self.table, exercise.to_row(exclude={"created_at"}))
        return self.get(new_id) or exercise.model_copy(update={"id": new_id})

    def replace_for_workout(
        self,
        workout_id: int,
        exercises: Sequence[WorkoutExercise],
    ) -> list[WorkoutExercise]:
        """Make ``exercises`` the plan's exercise list, in the order given.

        Editing a plan can rename, reorder, add and remove exercises in one
        pass, and reconciling that row by row would be more code than it is
        worth for a list of this size. The rewrite happens inside a single
        transaction, so a failure half way through leaves the plan exactly as
        it was rather than partly rewritten.
        """
        with self.db.transaction():
            self.db.execute(
                f"DELETE FROM {self.table} WHERE workout_id = ?",  # noqa: S608
                (workout_id,),
            )
            for position, exercise in enumerate(exercises):
                row = exercise.model_copy(
                    update={"workout_id": workout_id, "position": position}
                ).to_row(exclude={"created_at"})
                self.db.insert(self.table, row)
        logger.debug(
            "Plan %s now holds %s exercises", workout_id, len(exercises)
        )
        return self.list_for_workout(workout_id)

    def delete_for_workout(self, workout_id: int) -> int:
        """Remove every exercise of one plan. Returns how many went."""
        with self.db.transaction():
            cursor = self.db.execute(
                f"DELETE FROM {self.table} WHERE workout_id = ?",  # noqa: S608
                (workout_id,),
            )
        return cursor.rowcount
