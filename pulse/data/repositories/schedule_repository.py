"""Storage for the recurring weekly school schedule."""

from __future__ import annotations

from datetime import time

from pulse.core.datetime_utils import format_time
from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.models import SchoolScheduleEntry
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class ScheduleRepository(BaseRepository):
    """Reads and writes weekly timetable entries."""

    table = "school_schedule"

    def add(self, entry: SchoolScheduleEntry) -> SchoolScheduleEntry:
        with self.db.transaction():
            new_id = self.db.insert(self.table, entry.to_row(exclude={"created_at"}))
        logger.debug("Schedule entry added id=%s day=%s", new_id, entry.day_of_week)
        return self.get(new_id) or entry.model_copy(update={"id": new_id})

    def update(self, entry: SchoolScheduleEntry) -> SchoolScheduleEntry:
        """Write an edited timetable entry back."""
        if entry.id is None:
            raise RecordNotFoundError(
                "That schedule entry cannot be updated because it was never saved.",
                detail="entry.id is None",
            )
        if not self.update_columns(entry.id, entry.to_row(exclude={"created_at"})):
            raise RecordNotFoundError(
                "That schedule entry no longer exists.",
                detail=f"school_schedule id={entry.id}",
            )
        logger.debug("Schedule entry updated id=%s", entry.id)
        return self.get(entry.id) or entry

    def get(self, entry_id: int) -> SchoolScheduleEntry | None:
        row = self._row_by_id(entry_id)
        return SchoolScheduleEntry.from_row(row) if row is not None else None

    def list_all(self) -> list[SchoolScheduleEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY day_of_week, start_time"  # noqa: S608
        )
        return [SchoolScheduleEntry.from_row(row) for row in rows]

    def list_for_day(self, day_of_week: int) -> list[SchoolScheduleEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE day_of_week = ? ORDER BY start_time",  # noqa: S608
            (day_of_week,),
        )
        return [SchoolScheduleEntry.from_row(row) for row in rows]

    def list_upcoming_on_day(
        self,
        day_of_week: int,
        after: time,
        limit: int = 4,
    ) -> list[SchoolScheduleEntry]:
        """Entries on ``day_of_week`` that have not finished yet at ``after``."""
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} "  # noqa: S608
            "WHERE day_of_week = ? AND end_time > ? ORDER BY start_time LIMIT ?",
            (day_of_week, format_time(after), max(1, limit)),
        )
        return [SchoolScheduleEntry.from_row(row) for row in rows]

    def by_day(self) -> dict[int, list[SchoolScheduleEntry]]:
        """Every entry grouped by weekday, each day's list in time order."""
        grouped: dict[int, list[SchoolScheduleEntry]] = {day: [] for day in range(7)}
        for entry in self.list_all():
            grouped[entry.day_of_week].append(entry)
        return grouped

    def count_for_day(self, day_of_week: int) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE day_of_week = ?",  # noqa: S608
                (day_of_week,),
                default=0,
            )
            or 0
        )
