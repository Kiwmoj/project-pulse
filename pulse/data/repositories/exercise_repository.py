"""Storage for the exercise catalogue: one row per movement."""

from __future__ import annotations

from datetime import date

from pulse.core.errors import DuplicateRecordError
from pulse.core.logging_setup import get_logger
from pulse.data.models import Exercise
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)

#: Order keys, looked up rather than interpolated, so a caller cannot inject.
_ORDER_BY: dict[str, str] = {
    "name": "name COLLATE NOCASE ASC",
    "newest": "id DESC",
    "group": "muscle_group ASC, name COLLATE NOCASE ASC",
}


class ExerciseRepository(BaseRepository):
    """Reads and writes catalogue entries.

    A name is unique, case ignored: "Bench press" and "bench press" are the
    same movement, and letting both exist would split its history in two.
    """

    table = "exercises"

    # ------------------------------------------------------------------ reads

    def get(self, exercise_id: int) -> Exercise | None:
        row = self._row_by_id(exercise_id)
        return Exercise.from_row(row) if row is not None else None

    def by_name(self, name: str) -> Exercise | None:
        """Find an entry by name, ignoring case and surrounding space."""
        row = self.db.query_one(
            f"SELECT * FROM {self.table} WHERE name = ? COLLATE NOCASE",  # noqa: S608
            (name.strip(),),
        )
        return Exercise.from_row(row) if row is not None else None

    def list_all(self, *, sort: str = "name") -> list[Exercise]:
        order = _ORDER_BY.get(sort, _ORDER_BY["name"])
        rows = self.db.query_all(f"SELECT * FROM {self.table} ORDER BY {order}")  # noqa: S608
        return [Exercise.from_row(row) for row in rows]

    def list_filtered(
        self,
        *,
        groups: list[str] | None = None,
        sort: str = "name",
    ) -> list[Exercise]:
        params: list[object] = []
        where = ""
        if groups:
            placeholders = ", ".join("?" for _ in groups)
            where = f" WHERE muscle_group IN ({placeholders})"
            params.extend(groups)
        order = _ORDER_BY.get(sort, _ORDER_BY["name"])
        rows = self.db.query_all(
            f"SELECT * FROM {self.table}{where} ORDER BY {order}",  # noqa: S608
            tuple(params),
        )
        return [Exercise.from_row(row) for row in rows]

    def group_counts(self) -> dict[str, int]:
        """How many entries each muscle group holds. Empty groups are absent."""
        rows = self.db.query_all(
            f"SELECT muscle_group, COUNT(*) AS total FROM {self.table} "  # noqa: S608
            "GROUP BY muscle_group"
        )
        return {str(row["muscle_group"]): int(row["total"]) for row in rows}

    # ----------------------------------------------------------------- writes

    def add(self, exercise: Exercise) -> Exercise:
        """Store a new entry, refusing a name the catalogue already holds."""
        existing = self.by_name(exercise.name)
        if existing is not None:
            raise DuplicateRecordError(
                f'"{existing.name}" is already in your exercises.'
            )
        new_id = self.db.insert(self.table, exercise.to_row(exclude={"created_at"}))
        logger.info("Exercise added: %s (%s)", exercise.name, exercise.muscle_group)
        return exercise.model_copy(update={"id": new_id})

    def update(self, exercise: Exercise) -> Exercise:
        """Rewrite an entry, refusing a rename onto another entry's name."""
        if exercise.id is None:
            raise ValueError("an exercise must be saved before it can be updated")
        clash = self.by_name(exercise.name)
        if clash is not None and clash.id != exercise.id:
            raise DuplicateRecordError(
                f'"{clash.name}" is already in your exercises.'
            )
        self.update_columns(exercise.id, exercise.to_row(exclude={"created_at"}))
        return exercise

    def ensure(self, name: str, *, muscle_group: str = "full_body") -> Exercise:
        """Return the entry for ``name``, creating it if it is not there yet.

        Logging a set against a movement that is not in the catalogue should
        add it rather than refuse: the catalogue is a record of what has been
        done, not a list that has to be curated first.
        """
        existing = self.by_name(name)
        if existing is not None:
            return existing
        return self.add(Exercise(name=name.strip(), muscle_group=muscle_group))

    def last_used(self) -> dict[int, date]:
        """When each entry was last logged, from the sets themselves."""
        rows = self.db.query_all(
            "SELECT s.exercise_id AS entry, MAX(a.occurred_on) AS last_on "
            "FROM exercise_sets s JOIN activities a ON a.id = s.activity_id "
            "WHERE s.exercise_id IS NOT NULL GROUP BY s.exercise_id"
        )
        from pulse.core.datetime_utils import parse_iso_date

        return {
            int(row["entry"]): parse_iso_date(str(row["last_on"]))
            for row in rows
            if row["last_on"]
        }


__all__ = ["ExerciseRepository"]
