"""Storage for journal entries."""

from __future__ import annotations

from datetime import date

from pulse.core.logging_setup import get_logger
from pulse.data.models import JournalEntry
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class JournalRepository(BaseRepository):
    """Reads and writes reflection entries."""

    table = "journal_entries"

    def add(self, entry: JournalEntry) -> JournalEntry:
        with self.db.transaction():
            new_id = self.db.insert(self.table, entry.to_row(exclude={"created_at"}))
        logger.debug("Journal entry saved id=%s", new_id)
        return self.get(new_id) or entry.model_copy(update={"id": new_id})

    def get(self, entry_id: int) -> JournalEntry | None:
        row = self._row_by_id(entry_id)
        return JournalEntry.from_row(row) if row is not None else None

    def list_recent(self, limit: int = 5) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY entry_date DESC, id DESC LIMIT ?",  # noqa: S608
            (max(1, limit),),
        )
        return [JournalEntry.from_row(row) for row in rows]

    def list_for_date(self, day: date) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE entry_date = ? ORDER BY id",  # noqa: S608
            (day.isoformat(),),
        )
        return [JournalEntry.from_row(row) for row in rows]

    def list_days(self) -> list[date]:
        """Every day that carries an entry, oldest first, one date per day."""
        rows = self.db.query_all(
            f"SELECT DISTINCT entry_date FROM {self.table} ORDER BY entry_date"  # noqa: S608
        )
        return [date.fromisoformat(str(row["entry_date"])) for row in rows]

    def latest(self) -> JournalEntry | None:
        entries = self.list_recent(limit=1)
        return entries[0] if entries else None

    def update_body(self, entry_id: int, body: str) -> JournalEntry | None:
        """Replace an entry's text, validating it before it reaches storage."""
        current = self.get(entry_id)
        if current is None:
            return None
        validated = current.model_copy(update={"body": body})
        JournalEntry.model_validate(validated.model_dump())
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET body = ? WHERE id = ?",  # noqa: S608
                (validated.body, entry_id),
            )
        return self.get(entry_id)
