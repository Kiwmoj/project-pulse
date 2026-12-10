"""Storage for training plans."""

from __future__ import annotations

from typing import Sequence

from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.models import Workout
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)

#: Orders the plan library offers. Looked up, never interpolated from input.
_ORDER_BY: dict[str, str] = {
    "name": "name COLLATE NOCASE ASC",
    "newest": "id DESC",
    "longest": "planned_minutes DESC, name COLLATE NOCASE ASC",
    "shortest": "planned_minutes ASC, name COLLATE NOCASE ASC",
}


class WorkoutRepository(BaseRepository):
    """Reads and writes workout plan headers.

    The exercises inside a plan are rows of their own; they live in
    :class:`~pulse.data.repositories.workout_exercise_repository.WorkoutExerciseRepository`.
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

    def list_filtered(
        self,
        *,
        focuses: Sequence[str] | None = None,
        sort: str = "name",
    ) -> list[Workout]:
        """Plans, optionally narrowed to some focuses, in a chosen order.

        ``focuses`` entries are bound as parameters and the sort key is looked
        up in a fixed table, so neither can inject SQL.
        """
        where = ""
        params: list[object] = []
        if focuses:
            placeholders = ", ".join("?" for _ in focuses)
            where = f" WHERE focus IN ({placeholders})"
            params.extend(focuses)
        order = _ORDER_BY.get(sort, _ORDER_BY["name"])
        rows = self.db.query_all(
            f"SELECT * FROM {self.table}{where} ORDER BY {order}",  # noqa: S608
            tuple(params),
        )
        return [Workout.from_row(row) for row in rows]

    def update(self, workout: Workout) -> Workout:
        """Write an edited plan back. The record must already exist."""
        if workout.id is None:
            raise RecordNotFoundError(
                "That plan cannot be updated because it was never saved.",
                detail="workout.id is None",
            )
        changed = self.update_columns(workout.id, workout.to_row(exclude={"created_at"}))
        if not changed:
            raise RecordNotFoundError(
                "That plan no longer exists.",
                detail=f"workouts id={workout.id}",
            )
        logger.debug("Workout updated id=%s", workout.id)
        return self.get(workout.id) or workout

    def rename(self, workout_id: int, name: str) -> Workout | None:
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET name = ? WHERE id = ?",  # noqa: S608
                (name, workout_id),
            )
        return self.get(workout_id)

    def focus_counts(self) -> dict[str, int]:
        """How many plans exist per focus, for the library's filter chips."""
        rows = self.db.query_all(
            f"SELECT focus, COUNT(*) AS plans FROM {self.table} GROUP BY focus"  # noqa: S608
        )
        return {str(row["focus"]): int(row["plans"] or 0) for row in rows}
