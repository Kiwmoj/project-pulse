"""Storage for the daily check-in: one row a day, and only if there is one."""

from __future__ import annotations

from datetime import date

from pulse.core.datetime_utils import iso_now
from pulse.core.logging_setup import get_logger
from pulse.data.models import CheckIn
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class CheckInRepository(BaseRepository):
    """Reads and writes daily check-ins.

    A day has at most one, enforced by the schema rather than by checking
    first. Saving the same day again updates what is there, so a student can
    change their mind about how a day felt without losing the day.

    :meth:`save` replaces that day's answers rather than merging them: a
    rating left out is a rating cleared. The form always sends every answer,
    including the ones left blank, so what is on screen and what is stored
    are the same thing.
    """

    table = "checkins"

    # ---------------------------------------------------------------- writes

    def save(self, entry: CheckIn) -> CheckIn:
        existing = self.get_for_date(entry.entry_date)
        values = entry.to_row(exclude={"created_at", "updated_at"})
        if existing is not None and existing.id is not None:
            values["updated_at"] = iso_now()
            self.update_columns(existing.id, values)
            logger.debug("Check-in updated for %s", entry.entry_date)
            return self.get(existing.id) or entry
        with self.db.transaction():
            new_id = self.db.insert(self.table, values)
        logger.debug("Check-in written for %s", entry.entry_date)
        return self.get(new_id) or entry.model_copy(update={"id": new_id})

    # ----------------------------------------------------------------- reads

    def get(self, entry_id: int) -> CheckIn | None:
        row = self._row_by_id(entry_id)
        return CheckIn.from_row(row) if row is not None else None

    def get_for_date(self, day: date) -> CheckIn | None:
        row = self.db.query_one(
            f"SELECT * FROM {self.table} WHERE entry_date = ?",  # noqa: S608
            (day.isoformat(),),
        )
        return CheckIn.from_row(row) if row is not None else None

    def list_between(self, start: date, end: date) -> list[CheckIn]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE entry_date BETWEEN ? AND ? "  # noqa: S608
            "ORDER BY entry_date",
            (start.isoformat(), end.isoformat()),
        )
        return [CheckIn.from_row(row) for row in rows]

    def list_recent(self, limit: int = 14) -> list[CheckIn]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY entry_date DESC LIMIT ?",  # noqa: S608
            (limit,),
        )
        return [CheckIn.from_row(row) for row in rows]

    def latest(self) -> CheckIn | None:
        rows = self.list_recent(limit=1)
        return rows[0] if rows else None
