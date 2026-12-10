"""Storage for training plans."""

from __future__ import annotations

from pulse.core.logging_setup import get_logger
from pulse.data.models import Workout
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class WorkoutRepository(BaseRepository):
    """Reads and writes workout plans.

    Phase 1 stores the plan header. Exercises, sets and progression belong to
    the Training module and will arrive as additive migrations.
    """

    table = "workouts"

    def add(self, workout: Workout) -> Workout:
        with self.db.transaction():
            new_id = self.db.insert(self.table, workout.to_row(exclude={"created_at"}))
        logger.debug("Workout saved id=%s focus=%s", new_id, workout.focus)
        return self.get(new_id) or workout.model_copy(update={"id": new_id})

    def get(self, workout_id: int) -> Workout | None:
        row = self._row_by_id(workout_id)
        return Workout.from_row(row) if row is not None else None

    def list_all(self) -> list[Workout]:
        rows = self.db.query_all(f"SELECT * FROM {self.table} ORDER BY name")  # noqa: S608
        return [Workout.from_row(row) for row in rows]

    def list_recent(self, limit: int = 5) -> list[Workout]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY id DESC LIMIT ?",  # noqa: S608
            (max(1, limit),),
        )
        return [Workout.from_row(row) for row in rows]

    def rename(self, workout_id: int, name: str) -> Workout | None:
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET name = ? WHERE id = ?",  # noqa: S608
                (name, workout_id),
            )
        return self.get(workout_id)
