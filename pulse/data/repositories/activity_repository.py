"""Storage for recorded activities."""

from __future__ import annotations

from datetime import date
from typing import Literal, Sequence

from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.models import Activity
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)

#: Sort orders the activity feed offers.
SortOrder = Literal["newest", "oldest", "longest", "shortest"]

_ORDER_BY: dict[str, str] = {
    "newest": "occurred_on DESC, id DESC",
    "oldest": "occurred_on ASC, id ASC",
    "longest": "duration_minutes DESC, occurred_on DESC",
    "shortest": "duration_minutes ASC, occurred_on DESC",
}


class ActivityRepository(BaseRepository):
    """Reads and writes movement, sport and study-break records."""

    table = "activities"

    # ----------------------------------------------------------------- writes

    def add(self, activity: Activity) -> Activity:
        """Store one activity and return it with its assigned id."""
        with self.db.transaction():
            new_id = self.db.insert(self.table, activity.to_row(exclude={"created_at"}))
        logger.debug("Activity recorded id=%s type=%s", new_id, activity.activity_type)
        return self.get(new_id) or activity.model_copy(update={"id": new_id})

    def add_many(self, activities: list[Activity]) -> int:
        """Store several activities in a single transaction."""
        if not activities:
            return 0
        with self.db.transaction():
            for activity in activities:
                self.db.insert(self.table, activity.to_row(exclude={"created_at"}))
        return len(activities)

    def update(self, activity: Activity) -> Activity:
        """Write an edited activity back. The record must already exist."""
        if activity.id is None:
            raise RecordNotFoundError(
                "That activity cannot be updated because it was never saved.",
                detail="activity.id is None",
            )
        changed = self.update_columns(
            activity.id, activity.to_row(exclude={"created_at"})
        )
        if not changed:
            raise RecordNotFoundError(
                "That activity no longer exists.",
                detail=f"activities id={activity.id}",
            )
        logger.debug("Activity updated id=%s", activity.id)
        return self.get(activity.id) or activity

    # ------------------------------------------------------------------ reads

    def get(self, activity_id: int) -> Activity | None:
        row = self._row_by_id(activity_id)
        return Activity.from_row(row) if row is not None else None

    def list_recent(self, limit: int = 5) -> list[Activity]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} "  # noqa: S608
            "ORDER BY occurred_on DESC, id DESC LIMIT ?",
            (max(1, limit),),
        )
        return [Activity.from_row(row) for row in rows]

    def list_for_date(self, day: date) -> list[Activity]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE occurred_on = ? ORDER BY id",  # noqa: S608
            (day.isoformat(),),
        )
        return [Activity.from_row(row) for row in rows]

    def list_between(self, start: date, end: date) -> list[Activity]:
        """Activities in the inclusive date range, oldest first."""
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? ORDER BY occurred_on, id",
            (start.isoformat(), end.isoformat()),
        )
        return [Activity.from_row(row) for row in rows]

    def list_filtered(
        self,
        *,
        types: Sequence[str] | None = None,
        start: date | None = None,
        end: date | None = None,
        sort: str = "newest",
        limit: int | None = None,
    ) -> list[Activity]:
        """The activity feed query: optional type and date filters, sorted.

        ``types`` entries are matched as parameters, never interpolated, and
        the sort key is looked up in a fixed table, so neither can inject SQL.
        """
        clauses: list[str] = []
        params: list[object] = []

        if types:
            placeholders = ", ".join("?" for _ in types)
            clauses.append(f"activity_type IN ({placeholders})")
            params.extend(types)
        if start is not None:
            clauses.append("occurred_on >= ?")
            params.append(start.isoformat())
        if end is not None:
            clauses.append("occurred_on <= ?")
            params.append(end.isoformat())

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        order = _ORDER_BY.get(sort, _ORDER_BY["newest"])
        sql = f"SELECT * FROM {self.table}{where} ORDER BY {order}"  # noqa: S608
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, limit))

        return [Activity.from_row(row) for row in self.db.query_all(sql, tuple(params))]

    def list_for_workout(self, workout_id: int, limit: int | None = None) -> list[Activity]:
        """Sessions recorded from one training plan, newest first."""
        sql = (
            f"SELECT * FROM {self.table} WHERE workout_id = ? "  # noqa: S608
            "ORDER BY occurred_on DESC, id DESC"
        )
        params: list[object] = [workout_id]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, limit))
        return [Activity.from_row(row) for row in self.db.query_all(sql, tuple(params))]

    # ------------------------------------------------------------ aggregates

    def usage_by_workout(self) -> dict[int, tuple[int, int, date]]:
        """Per plan, ``(sessions, total minutes, most recent date)``.

        Only plans that actually produced a session appear, so a plan with no
        recorded use is absent rather than present with zeros.
        """
        rows = self.db.query_all(
            "SELECT workout_id, COUNT(*) AS sessions, "
            "COALESCE(SUM(duration_minutes), 0) AS minutes, "
            f"MAX(occurred_on) AS last_on FROM {self.table} "  # noqa: S608
            "WHERE workout_id IS NOT NULL GROUP BY workout_id"
        )
        return {
            int(row["workout_id"]): (
                int(row["sessions"] or 0),
                int(row["minutes"] or 0),
                date.fromisoformat(str(row["last_on"])),
            )
            for row in rows
            if row["last_on"]
        }

    def total_minutes_between(self, start: date, end: date) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(duration_minutes), 0) FROM {self.table} "  # noqa: S608
                "WHERE occurred_on BETWEEN ? AND ?",
                (start.isoformat(), end.isoformat()),
                default=0,
            )
            or 0
        )

    def minutes_by_day(self, start: date, end: date) -> dict[date, int]:
        """Total minutes per day for days that have at least one activity."""
        rows = self.db.query_all(
            f"SELECT occurred_on, SUM(duration_minutes) AS minutes FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? GROUP BY occurred_on",
            (start.isoformat(), end.isoformat()),
        )
        return {date.fromisoformat(str(row["occurred_on"])): int(row["minutes"] or 0) for row in rows}

    def counts_by_day(self, start: date, end: date) -> dict[date, int]:
        """How many activities were recorded on each day that has any."""
        rows = self.db.query_all(
            f"SELECT occurred_on, COUNT(*) AS sessions FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? GROUP BY occurred_on",
            (start.isoformat(), end.isoformat()),
        )
        return {
            date.fromisoformat(str(row["occurred_on"])): int(row["sessions"] or 0)
            for row in rows
        }

    def count_between(self, start: date, end: date) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE occurred_on BETWEEN ? AND ?",  # noqa: S608
                (start.isoformat(), end.isoformat()),
                default=0,
            )
            or 0
        )

    def active_dates(self, start: date, end: date) -> list[date]:
        """Distinct dates with activity, newest first."""
        rows = self.db.query_all(
            f"SELECT DISTINCT occurred_on FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? ORDER BY occurred_on DESC",
            (start.isoformat(), end.isoformat()),
        )
        return [date.fromisoformat(str(row["occurred_on"])) for row in rows]

    def total_distance_between(self, start: date, end: date) -> float:
        """Kilometres recorded in the range. Activities with no distance add nothing."""
        return float(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(distance_km), 0) FROM {self.table} "  # noqa: S608
                "WHERE occurred_on BETWEEN ? AND ?",
                (start.isoformat(), end.isoformat()),
                default=0.0,
            )
            or 0.0
        )

    def minutes_by_type(self, start: date, end: date) -> dict[str, int]:
        """Minutes per activity type, for types that actually appear."""
        rows = self.db.query_all(
            f"SELECT activity_type, SUM(duration_minutes) AS minutes FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? GROUP BY activity_type "
            "ORDER BY minutes DESC",
            (start.isoformat(), end.isoformat()),
        )
        return {str(row["activity_type"]): int(row["minutes"] or 0) for row in rows}

    def last_date_by_type(self) -> dict[str, date]:
        """The most recent date each activity type was recorded on."""
        rows = self.db.query_all(
            f"SELECT activity_type, MAX(occurred_on) AS last_on FROM {self.table} "  # noqa: S608
            "GROUP BY activity_type"
        )
        return {
            str(row["activity_type"]): date.fromisoformat(str(row["last_on"]))
            for row in rows
            if row["last_on"]
        }

    def last_activity_date(self) -> date | None:
        value = self.db.query_scalar(f"SELECT MAX(occurred_on) FROM {self.table}")  # noqa: S608
        return date.fromisoformat(str(value)) if value else None
