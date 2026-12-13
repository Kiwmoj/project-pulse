"""Storage for level milestones: when each level was first reached."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import LevelMilestone
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class LevelMilestoneRepository(BaseRepository):
    """Reads and writes the dated record of levels reached.

    A milestone is written once and then left alone. The level someone is on
    today comes from the experience ledger, not from here, so these rows
    cannot drift out of step with it: they answer a different question, which
    is *when*.
    """

    table = "level_milestones"

    # ---------------------------------------------------------------- writes

    def record(self, milestone: LevelMilestone) -> LevelMilestone | None:
        """Write a milestone, or return ``None`` if that level is already in.

        Re-reaching a level after a deleted session took the points away does
        not rewrite the original day.
        """
        values = milestone.to_row(exclude={"reached_at"})
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        with self.db.transaction():
            cursor = self.db.execute(
                f"INSERT OR IGNORE INTO {self.table} ({columns}) "  # noqa: S608
                f"VALUES ({placeholders})",
                tuple(values.values()),
            )
        if cursor.rowcount == 0:
            return None
        logger.info("Level %s reached on %s", milestone.level, milestone.reached_on)
        return milestone

    # ----------------------------------------------------------------- reads

    def get(self, level: int) -> LevelMilestone | None:
        row = self.db.query_one(
            f"SELECT * FROM {self.table} WHERE level = ?",  # noqa: S608
            (level,),
        )
        return LevelMilestone.from_row(row) if row is not None else None

    def list_all(self) -> list[LevelMilestone]:
        """Every level reached, highest first."""
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY level DESC"  # noqa: S608
        )
        return [LevelMilestone.from_row(row) for row in rows]

    def highest(self) -> int:
        """The highest level ever reached, or 1 when none has been."""
        return int(
            self.db.query_scalar(
                f"SELECT COALESCE(MAX(level), 1) FROM {self.table}",  # noqa: S608
                default=1,
            )
            or 1
        )

    def reached_on(self, level: int) -> date | None:
        milestone = self.get(level)
        return milestone.reached_on if milestone is not None else None

    def exists(self, record_id: int) -> bool:
        """True when that level has been reached. Keyed by level, not ``id``."""
        return self.get(record_id) is not None

    def delete(self, record_id: int) -> bool:  # noqa: D102 - see below
        """Delete by level number.

        ``level`` is this table's primary key, so the inherited helper's
        ``WHERE id = ?`` would not match anything. Overriding it keeps the
        base class honest rather than leaving a method that silently fails.
        """
        with self.db.transaction():
            cursor = self.db.execute(
                f"DELETE FROM {self.table} WHERE level = ?",  # noqa: S608
                (record_id,),
            )
        return cursor.rowcount > 0
