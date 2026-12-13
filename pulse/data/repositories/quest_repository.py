"""Storage for personal quests and the steps recorded against them."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import Quest, QuestStep
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class QuestRepository(BaseRepository):
    """Reads and writes quests.

    Which quests are worth suggesting, and what counts towards one, belong to
    the quest service. This repository persists them and keeps the dates that
    say what happened to each: taken on, finished, or turned down.
    """

    table = "quests"

    # ---------------------------------------------------------------- writes

    def add(self, quest: Quest) -> Quest:
        with self.db.transaction():
            new_id = self.db.insert(
                self.table,
                quest.to_row(exclude={"created_at", "accepted_at", "completed_at"}),
            )
        return self.get(new_id) or quest.model_copy(update={"id": new_id})

    def save(self, quest: Quest) -> Quest:
        """Write the parts of a quest the student can change."""
        if quest.id is None:
            return self.add(quest)
        self.update_columns(
            quest.id,
            {
                "title": quest.title,
                "detail": quest.detail,
                "metric": quest.metric,
                "target": quest.target,
                "activity_type": quest.activity_type,
                "ends_on": quest.ends_on.isoformat() if quest.ends_on else None,
            },
        )
        return self.get(quest.id) or quest

    def set_status(
        self,
        quest_id: int,
        status: str,
        *,
        accepted_at: str | None = None,
        completed_at: str | None = None,
        starts_on: date | None = None,
        ends_on: date | None = None,
    ) -> Quest | None:
        """Move a quest on, recording the moment it moved."""
        values: dict[str, object] = {"status": status}
        if accepted_at is not None:
            values["accepted_at"] = accepted_at
        if completed_at is not None:
            values["completed_at"] = completed_at
        if starts_on is not None:
            values["starts_on"] = starts_on.isoformat()
        if ends_on is not None:
            values["ends_on"] = ends_on.isoformat()
        self.update_columns(quest_id, values)
        moved = self.get(quest_id)
        if moved is not None:
            logger.debug("Quest %s is now %s", quest_id, status)
        return moved

    # ----------------------------------------------------------------- reads

    def get(self, quest_id: int) -> Quest | None:
        row = self._row_by_id(quest_id)
        return Quest.from_row(row) if row is not None else None

    def list_all(self) -> list[Quest]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY id"  # noqa: S608
        )
        return [Quest.from_row(row) for row in rows]

    def list_with_status(self, *statuses: str) -> list[Quest]:
        if not statuses:
            return []
        marks = ", ".join("?" for _ in statuses)
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE status IN ({marks}) "  # noqa: S608
            "ORDER BY COALESCE(completed_at, accepted_at, created_at) DESC, id DESC",
            statuses,
        )
        return [Quest.from_row(row) for row in rows]

    def templates_seen(self) -> set[str]:
        """Suggestion codes already offered, taken on, finished or turned down."""
        rows = self.db.query_all(
            f"SELECT DISTINCT template FROM {self.table} WHERE template IS NOT NULL"  # noqa: S608
        )
        return {str(row["template"]) for row in rows}

    def count_with_status(self, status: str) -> int:
        return int(
            self.db.query_scalar(
                f"SELECT COUNT(*) FROM {self.table} WHERE status = ?",  # noqa: S608
                (status,),
                default=0,
            )
            or 0
        )


class QuestStepRepository(BaseRepository):
    """Reads and writes the steps recorded against a quest by hand."""

    table = "quest_progress"

    def add(self, step: QuestStep) -> QuestStep:
        with self.db.transaction():
            new_id = self.db.insert(self.table, step.to_row(exclude={"created_at"}))
        logger.debug("Quest step recorded: quest=%s on %s", step.quest_id, step.recorded_on)
        return self.get(new_id) or step.model_copy(update={"id": new_id})

    def get(self, step_id: int) -> QuestStep | None:
        row = self._row_by_id(step_id)
        return QuestStep.from_row(row) if row is not None else None

    def list_for_quest(self, quest_id: int) -> list[QuestStep]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE quest_id = ? "  # noqa: S608
            "ORDER BY recorded_on, id",
            (quest_id,),
        )
        return [QuestStep.from_row(row) for row in rows]

    def totals_by_quest(self) -> dict[int, int]:
        """``{quest_id: steps recorded}``, for every quest at once."""
        rows = self.db.query_all(
            f"SELECT quest_id, COALESCE(SUM(amount), 0) AS done "  # noqa: S608
            f"FROM {self.table} GROUP BY quest_id"
        )
        return {int(row["quest_id"]): int(row["done"]) for row in rows}

    def last_step_on(self, quest_id: int) -> date | None:
        value = self.db.query_scalar(
            f"SELECT MAX(recorded_on) FROM {self.table} WHERE quest_id = ?",  # noqa: S608
            (quest_id,),
        )
        return date.fromisoformat(str(value)) if value else None
