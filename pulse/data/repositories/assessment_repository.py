"""Storage for examinations, tests and work that falls due."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import Assessment
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class AssessmentRepository(BaseRepository):
    """Reads and writes dated assessments.

    Nothing here touches the weekly timetable: an examination written down
    here adds a row of its own rather than editing, moving or deleting what
    the student has already entered.
    """

    table = "assessments"

    # ---------------------------------------------------------------- writes

    def add(self, assessment: Assessment) -> Assessment:
        with self.db.transaction():
            new_id = self.db.insert(self.table, assessment.to_row(exclude={"created_at"}))
        logger.debug("Assessment added: %s on %s", assessment.title, assessment.due_on)
        return self.get(new_id) or assessment.model_copy(update={"id": new_id})

    def update(self, assessment: Assessment) -> Assessment:
        if assessment.id is None:
            return self.add(assessment)
        self.update_columns(assessment.id, assessment.to_row(exclude={"created_at"}))
        return self.get(assessment.id) or assessment

    def set_done(self, assessment_id: int, done: bool) -> Assessment | None:
        self.update_columns(assessment_id, {"is_done": 1 if done else 0})
        return self.get(assessment_id)

    # ----------------------------------------------------------------- reads

    def get(self, assessment_id: int) -> Assessment | None:
        row = self._row_by_id(assessment_id)
        return Assessment.from_row(row) if row is not None else None

    def list_all(self) -> list[Assessment]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY due_on, start_time, id"  # noqa: S608
        )
        return [Assessment.from_row(row) for row in rows]

    def list_upcoming(self, since: date, *, limit: int | None = None) -> list[Assessment]:
        sql = (
            f"SELECT * FROM {self.table} WHERE due_on >= ? AND is_done = 0 "  # noqa: S608
            "ORDER BY due_on, start_time, id"
        )
        params: tuple[object, ...] = (since.isoformat(),)
        if limit is not None:
            sql += " LIMIT ?"
            params = (since.isoformat(), limit)
        return [Assessment.from_row(row) for row in self.db.query_all(sql, params)]

    def list_between(self, start: date, end: date) -> list[Assessment]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE due_on BETWEEN ? AND ? "  # noqa: S608
            "ORDER BY due_on, start_time, id",
            (start.isoformat(), end.isoformat()),
        )
        return [Assessment.from_row(row) for row in rows]

    def list_for_day(self, day: date) -> list[Assessment]:
        return self.list_between(day, day)

    def list_past(self, before: date, *, limit: int = 10) -> list[Assessment]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE due_on < ? OR is_done = 1 "  # noqa: S608
            "ORDER BY due_on DESC, id DESC LIMIT ?",
            (before.isoformat(), limit),
        )
        return [Assessment.from_row(row) for row in rows]

    def count_upcoming(self, since: date) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} "  # noqa: S608
                "WHERE due_on >= ? AND is_done = 0",
                (since.isoformat(),),
                default=0,
            )
            or 0
        )

    def subjects_seen(self) -> list[str]:
        rows = self.db.query_all(
            f"SELECT DISTINCT subject FROM {self.table} "  # noqa: S608
            "WHERE subject IS NOT NULL AND trim(subject) != '' ORDER BY subject"
        )
        return [str(row["subject"]) for row in rows]
