"""Storage for achievements."""

from __future__ import annotations

from pulse.core.datetime_utils import iso_now
from pulse.core.logging_setup import get_logger
from pulse.data.models import Achievement
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class AchievementRepository(BaseRepository):
    """Reads and writes achievement definitions and their unlock state.

    Which achievements exist, and the rules that unlock them, belong to the
    Achievements module in a later phase. This repository only persists them.
    """

    table = "achievements"

    def add(self, achievement: Achievement) -> Achievement:
        with self.db.transaction():
            new_id = self.db.insert(self.table, achievement.to_row(exclude={"created_at"}))
        return self.get(new_id) or achievement.model_copy(update={"id": new_id})

    def get(self, achievement_id: int) -> Achievement | None:
        row = self._row_by_id(achievement_id)
        return Achievement.from_row(row) if row is not None else None

    def get_by_code(self, code: str) -> Achievement | None:
        row = self.db.query_one(f"SELECT * FROM {self.table} WHERE code = ?", (code,))  # noqa: S608
        return Achievement.from_row(row) if row is not None else None

    def list_all(self) -> list[Achievement]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY category, title"  # noqa: S608
        )
        return [Achievement.from_row(row) for row in rows]

    def list_unlocked(self, limit: int | None = None) -> list[Achievement]:
        sql = (
            f"SELECT * FROM {self.table} "  # noqa: S608
            "WHERE unlocked_at IS NOT NULL ORDER BY unlocked_at DESC"
        )
        params: tuple[object, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (max(1, limit),)
        return [Achievement.from_row(row) for row in self.db.query_all(sql, params)]

    def count_unlocked(self) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE unlocked_at IS NOT NULL",  # noqa: S608
                default=0,
            )
            or 0
        )

    def unlock(self, code: str, *, when: str | None = None) -> Achievement | None:
        """Mark an achievement unlocked. Re-unlocking keeps the original time."""
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET unlocked_at = COALESCE(unlocked_at, ?) "  # noqa: S608
                "WHERE code = ?",
                (when or iso_now(), code),
            )
        unlocked = self.get_by_code(code)
        if unlocked is not None:
            logger.debug("Achievement unlocked: %s", code)
        return unlocked
