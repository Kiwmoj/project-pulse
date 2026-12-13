"""Storage for achievements."""

from __future__ import annotations

from datetime import date

from pulse.core.datetime_utils import iso_now
from pulse.core.logging_setup import get_logger
from pulse.data.models import Achievement
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class AchievementRepository(BaseRepository):
    """Reads and writes achievement definitions and their unlock state.

    Which achievements exist, and the rules that unlock them, are defined in
    code by the achievement service; this repository only persists them, and
    keeps the one thing code cannot hold: whether the records have met the
    rule yet, and on what day.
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
            f"SELECT * FROM {self.table} ORDER BY category, position, title"  # noqa: S608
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

    def unlock(
        self,
        code: str,
        *,
        when: str | None = None,
        achieved_on: date | None = None,
    ) -> Achievement | None:
        """Mark an achievement unlocked. Re-unlocking keeps the original time.

        ``achieved_on`` is the day the records say it was earned; it is kept
        separately from the moment Pulse noticed, because a database recorded
        before the collection existed earned its achievements on the days it
        earned them, not on the day it was first opened.
        """
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET unlocked_at = COALESCE(unlocked_at, ?), "  # noqa: S608
                "achieved_on = COALESCE(achieved_on, ?) WHERE code = ?",
                (when or iso_now(), achieved_on.isoformat() if achieved_on else None, code),
            )
        unlocked = self.get_by_code(code)
        if unlocked is not None:
            logger.debug("Achievement unlocked: %s", code)
        return unlocked

    def ensure(self, definition: Achievement) -> Achievement:
        """Write a definition without disturbing what has been earned.

        Called for every achievement in the catalogue on start-up. A new code
        is inserted; a code that is already there has its wording and rule
        brought up to date, and keeps its unlock exactly as it was.
        """
        existing = self.get_by_code(definition.code)
        if existing is None:
            return self.add(definition)
        if existing.id is not None:
            self.update_columns(
                existing.id,
                {
                    "title": definition.title,
                    "description": definition.description,
                    "category": definition.category,
                    "rule": definition.rule,
                    "target": definition.target,
                    "xp_reward": definition.xp_reward,
                    "position": definition.position,
                },
            )
        return self.get_by_code(definition.code) or existing

