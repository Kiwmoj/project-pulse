"""Storage for the experience ledger."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import XPEvent
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class XPRepository(BaseRepository):
    """Reads and writes experience awards.

    Which rules exist and what they are worth belongs to the XP service. This
    repository only persists what that service decided, and refuses to persist
    the same award twice: ``(rule, source_key)`` is unique in the schema, and
    :meth:`award` leans on that rather than on a check-then-insert that two
    calls could both pass.
    """

    table = "xp_events"

    # ---------------------------------------------------------------- writes

    def award(self, event: XPEvent) -> XPEvent | None:
        """Record one award, or return ``None`` if it was already granted.

        The caller does not have to know whether the award exists; asking for
        it twice is how an idempotent rule is meant to be used.
        """
        values = event.to_row(exclude={"awarded_at"})
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        with self.db.transaction():
            cursor = self.db.execute(
                f"INSERT OR IGNORE INTO {self.table} ({columns}) "  # noqa: S608
                f"VALUES ({placeholders})",
                tuple(values.values()),
            )
            new_id = cursor.lastrowid
        if cursor.rowcount == 0:
            return None
        logger.debug("XP awarded: %s %+d (%s)", event.rule, event.points, event.source_key)
        return event.model_copy(update={"id": new_id})

    def revoke(self, rule: str, source_key: str) -> bool:
        """Remove one award. Used when the record behind it changed."""
        with self.db.transaction():
            cursor = self.db.execute(
                f"DELETE FROM {self.table} WHERE rule = ? AND source_key = ?",  # noqa: S608
                (rule, source_key),
            )
        return cursor.rowcount > 0

    def revoke_source(self, source_key: str) -> int:
        """Remove every award made for one source. Returns how many went."""
        with self.db.transaction():
            cursor = self.db.execute(
                f"DELETE FROM {self.table} WHERE source_key = ?",  # noqa: S608
                (source_key,),
            )
        return cursor.rowcount

    # ----------------------------------------------------------------- reads

    def get(self, event_id: int) -> XPEvent | None:
        row = self._row_by_id(event_id)
        return XPEvent.from_row(row) if row is not None else None

    def total(self) -> int:
        """Every point currently held. The level is worked out from this."""
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(points), 0) FROM {self.table}",  # noqa: S608
                default=0,
            )
            or 0
        )

    def total_on(self, day: date) -> int:
        """Points credited to one day, which is what the daily cap counts."""
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(points), 0) FROM {self.table} "  # noqa: S608
                "WHERE occurred_on = ?",
                (day.isoformat(),),
                default=0,
            )
            or 0
        )

    def total_between(self, start: date, end: date) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(SUM(points), 0) FROM {self.table} "  # noqa: S608
                "WHERE occurred_on BETWEEN ? AND ?",
                (start.isoformat(), end.isoformat()),
                default=0,
            )
            or 0
        )

    def list_recent(self, limit: int = 12) -> list[XPEvent]:
        """The newest awards first, for the history list."""
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} "  # noqa: S608
            "ORDER BY occurred_on DESC, id DESC LIMIT ?",
            (max(1, limit),),
        )
        return [XPEvent.from_row(row) for row in rows]

    def list_for_source(self, source_key: str) -> list[XPEvent]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE source_key = ? ORDER BY rule",  # noqa: S608
            (source_key,),
        )
        return [XPEvent.from_row(row) for row in rows]

    def list_all(self) -> list[XPEvent]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY occurred_on, id"  # noqa: S608
        )
        return [XPEvent.from_row(row) for row in rows]

    def rule_totals(self) -> dict[str, int]:
        """Points earned per rule, for the breakdown of where they came from."""
        rows = self.db.query_all(
            f"SELECT rule, SUM(points) AS points, COUNT(*) AS awards "  # noqa: S608
            f"FROM {self.table} GROUP BY rule"
        )
        return {str(row["rule"]): int(row["points"]) for row in rows}

    def daily_totals(self, start: date, end: date) -> dict[date, int]:
        """Points per day across a range, for the recent-history chart."""
        rows = self.db.query_all(
            f"SELECT occurred_on, SUM(points) AS points FROM {self.table} "  # noqa: S608
            "WHERE occurred_on BETWEEN ? AND ? GROUP BY occurred_on",
            (start.isoformat(), end.isoformat()),
        )
        return {date.fromisoformat(str(row["occurred_on"])): int(row["points"]) for row in rows}

    def awarded_rules_by_source(self) -> dict[str, dict[str, tuple[int, str]]]:
        """``{source_key: {rule: (points, detail)}}`` for every award on record.

        The XP service reconciles the whole ledger against the records in one
        pass, and doing that one query per session would be one query per
        session. This is that pass's single read.
        """
        awarded: dict[str, dict[str, tuple[int, str]]] = {}
        for row in self.db.query_all(
            f"SELECT source_key, rule, points, detail FROM {self.table}"  # noqa: S608
        ):
            awarded.setdefault(str(row["source_key"]), {})[str(row["rule"])] = (
                int(row["points"]),
                str(row["detail"]),
            )
        return awarded
