"""Storage for the sets actually performed inside a recorded session."""

from __future__ import annotations

from datetime import date
from typing import Sequence

from pulse.core.datetime_utils import parse_iso_date
from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.models import ExerciseSet
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class ExerciseSetRepository(BaseRepository):
    """Reads and writes logged sets.

    Sets belong to the session they happened in, so they are written and
    replaced a session at a time rather than row by row.
    """

    table = "exercise_sets"

    # ------------------------------------------------------------------ reads

    def list_for_activity(self, activity_id: int) -> list[ExerciseSet]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE activity_id = ? "  # noqa: S608
            "ORDER BY position, set_number, id",
            (activity_id,),
        )
        return [ExerciseSet.from_row(row) for row in rows]

    def by_activity(self) -> dict[int, list[ExerciseSet]]:
        """Every set, grouped by the session it belongs to, in one query."""
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY activity_id, position, set_number, id"  # noqa: S608
        )
        grouped: dict[int, list[ExerciseSet]] = {}
        for row in rows:
            logged = ExerciseSet.from_row(row)
            if logged.activity_id is None:  # pragma: no cover - column is NOT NULL
                continue
            grouped.setdefault(logged.activity_id, []).append(logged)
        return grouped

    def list_for_exercise(self, exercise_id: int) -> list[tuple[date, ExerciseSet]]:
        """Every set of one movement, with the day it was done, oldest first.

        The day comes from the session rather than from the set, because a
        set has no date of its own: it happened when the session happened.
        """
        rows = self.db.query_all(
            "SELECT s.*, a.occurred_on AS occurred_on FROM exercise_sets s "
            "JOIN activities a ON a.id = s.activity_id "
            "WHERE s.exercise_id = ? ORDER BY a.occurred_on, s.position, s.set_number",
            (exercise_id,),
        )
        logged: list[tuple[date, ExerciseSet]] = []
        for row in rows:
            fields = dict(row)
            day = parse_iso_date(str(fields.pop("occurred_on")))
            logged.append((day, ExerciseSet.from_row(fields)))
        return logged

    def counts_by_exercise(self) -> dict[int, int]:
        """How many sets each catalogue entry has to its name."""
        rows = self.db.query_all(
            f"SELECT exercise_id AS entry, COUNT(*) AS total FROM {self.table} "  # noqa: S608
            "WHERE exercise_id IS NOT NULL GROUP BY exercise_id"
        )
        return {int(row["entry"]): int(row["total"]) for row in rows}

    def session_counts_by_exercise(self) -> dict[int, int]:
        """How many separate sessions each catalogue entry appears in."""
        rows = self.db.query_all(
            "SELECT exercise_id AS entry, COUNT(DISTINCT activity_id) AS total "
            f"FROM {self.table} WHERE exercise_id IS NOT NULL GROUP BY exercise_id"  # noqa: S608
        )
        return {int(row["entry"]): int(row["total"]) for row in rows}

    def counts_by_activity(self) -> dict[int, int]:
        """How many sets each session has, in one query.

        Asking per session is one query per row, which the journey feels at
        a few thousand sessions; this is the same answer in one read.
        """
        rows = self.db.query_all(
            f"SELECT activity_id AS entry, COUNT(*) AS total FROM {self.table} "  # noqa: S608
            "GROUP BY activity_id"
        )
        return {int(row["entry"]): int(row["total"]) for row in rows}

    def count_for_activity(self, activity_id: int) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE activity_id = ?",  # noqa: S608
                (activity_id,),
                default=0,
            )
        )

    # ----------------------------------------------------------------- writes

    def replace_for_activity(
        self, activity_id: int, sets: Sequence[ExerciseSet]
    ) -> list[ExerciseSet]:
        """Make the stored sets for one session exactly ``sets``.

        Delete-then-insert inside one transaction: a session is logged as a
        whole, and a half-rewritten log would be worse than either version.
        """
        if activity_id is None:
            raise RecordNotFoundError("a session must be saved before its sets are")

        stored: list[ExerciseSet] = []
        with self.db.transaction():
            self.delete_for_activity(activity_id)
            for logged in sets:
                row = logged.model_copy(
                    update={"activity_id": activity_id}
                ).to_row(exclude={"created_at"})
                new_id = self.db.insert(self.table, row)
                stored.append(
                    logged.model_copy(update={"id": new_id, "activity_id": activity_id})
                )
        logger.info("Logged %d set(s) for session %s", len(stored), activity_id)
        return stored

    def delete_for_activity(self, activity_id: int) -> int:
        return self.db.execute(
            f"DELETE FROM {self.table} WHERE activity_id = ?",  # noqa: S608
            (activity_id,),
        )


__all__ = ["ExerciseSetRepository"]
