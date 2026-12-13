"""Storage for focus sessions."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import FocusSession
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class FocusSessionRepository(BaseRepository):
    """Reads and writes study sessions.

    The row is written when the session starts and updated while it runs, so
    what is on disk is never more than one tick behind what the clock shows.
    """

    table = "focus_sessions"

    # ---------------------------------------------------------------- writes

    def start(self, session: FocusSession) -> FocusSession:
        with self.db.transaction():
            new_id = self.db.insert(self.table, session.to_row())
        logger.debug("Focus session started: %s", new_id)
        return self.get(new_id) or session.model_copy(update={"id": new_id})

    def record_progress(
        self, session_id: int, *, focus_seconds: int, break_seconds: int
    ) -> None:
        """Write the clock down as it runs, so a crash loses seconds, not hours."""
        self.update_columns(
            session_id,
            {"focus_seconds": focus_seconds, "break_seconds": break_seconds},
        )

    def close(
        self,
        session_id: int,
        *,
        status: str,
        ended_at: str,
        focus_seconds: int | None = None,
        break_seconds: int | None = None,
        notes: str | None = None,
    ) -> FocusSession | None:
        values: dict[str, object] = {"status": status, "ended_at": ended_at}
        if focus_seconds is not None:
            values["focus_seconds"] = focus_seconds
        if break_seconds is not None:
            values["break_seconds"] = break_seconds
        if notes is not None:
            values["notes"] = notes or None
        self.update_columns(session_id, values)
        return self.get(session_id)

    def set_notes(self, session_id: int, notes: str | None) -> FocusSession | None:
        self.update_columns(session_id, {"notes": notes or None})
        return self.get(session_id)

    # ----------------------------------------------------------------- reads

    def get(self, session_id: int) -> FocusSession | None:
        row = self._row_by_id(session_id)
        return FocusSession.from_row(row) if row is not None else None

    def list_running(self) -> list[FocusSession]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE status = 'running' ORDER BY id"  # noqa: S608
        )
        return [FocusSession.from_row(row) for row in rows]

    def list_for_day(self, day: date) -> list[FocusSession]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE occurred_on = ? "  # noqa: S608
            "ORDER BY started_at",
            (day.isoformat(),),
        )
        return [FocusSession.from_row(row) for row in rows]

    def list_recent(self, limit: int = 20) -> list[FocusSession]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE status != 'running' "  # noqa: S608
            "ORDER BY started_at DESC, id DESC LIMIT ?",
            (limit,),
        )
        return [FocusSession.from_row(row) for row in rows]

    def list_between(self, start: date, end: date) -> list[FocusSession]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE occurred_on BETWEEN ? AND ? "  # noqa: S608
            "ORDER BY occurred_on, started_at",
            (start.isoformat(), end.isoformat()),
        )
        return [FocusSession.from_row(row) for row in rows]

    def seconds_on(self, day: date) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(focus_seconds), 0) FROM {self.table} "  # noqa: S608
                "WHERE occurred_on = ?",
                (day.isoformat(),),
                default=0,
            )
            or 0
        )

    def daily_seconds(self, start: date, end: date) -> dict[date, int]:
        rows = self.db.query_all(
            f"SELECT occurred_on, COALESCE(SUM(focus_seconds), 0) AS seconds "  # noqa: S608
            f"FROM {self.table} WHERE occurred_on BETWEEN ? AND ? "
            "GROUP BY occurred_on",
            (start.isoformat(), end.isoformat()),
        )
        return {date.fromisoformat(str(row["occurred_on"])): int(row["seconds"]) for row in rows}

    def subject_seconds(self, start: date, end: date) -> dict[str, int]:
        """What the time went on, for the subjects that were named."""
        rows = self.db.query_all(
            f"SELECT subject, COALESCE(SUM(focus_seconds), 0) AS seconds "  # noqa: S608
            f"FROM {self.table} WHERE occurred_on BETWEEN ? AND ? "
            "AND subject IS NOT NULL AND trim(subject) != '' "
            "GROUP BY subject ORDER BY seconds DESC",
            (start.isoformat(), end.isoformat()),
        )
        return {str(row["subject"]): int(row["seconds"]) for row in rows}

    def subjects_seen(self, limit: int = 12) -> list[str]:
        rows = self.db.query_all(
            f"SELECT DISTINCT subject FROM {self.table} "  # noqa: S608
            "WHERE subject IS NOT NULL AND trim(subject) != '' "
            "ORDER BY started_at DESC LIMIT ?",
            (limit,),
        )
        return [str(row["subject"]) for row in rows]
