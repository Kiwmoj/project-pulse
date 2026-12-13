"""Storage for journal entries and the tags on them.

Entries and tags are written together in one transaction: an entry whose
tags failed to save would be an entry the student cannot find again.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Sequence

from pulse.core.datetime_utils import iso_now
from pulse.core.logging_setup import get_logger
from pulse.data.models import JournalEntry, clean_tags
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)

#: The columns the entry itself owns; ``tags`` is assembled from its own table.
_ENTRY_EXCLUDE = {"created_at", "updated_at", "tags"}


class JournalRepository(BaseRepository):
    """Reads and writes reflection entries, with their tags attached."""

    table = "journal_entries"

    # ---------------------------------------------------------------- writes

    def add(self, entry: JournalEntry) -> JournalEntry:
        with self.db.transaction():
            new_id = self.db.insert(self.table, entry.to_row(exclude=_ENTRY_EXCLUDE))
            self._write_tags(new_id, entry.tags)
        logger.debug("Journal entry saved id=%s (%s tags)", new_id, len(entry.tags))
        return self.get(new_id) or entry.model_copy(update={"id": new_id})

    def save(self, entry: JournalEntry) -> JournalEntry:
        """Update a stored entry in place, tags included."""
        if entry.id is None:
            return self.add(entry)
        values = entry.to_row(exclude=_ENTRY_EXCLUDE)
        values["updated_at"] = iso_now()
        with self.db.transaction():
            self.update_columns(entry.id, values)
            self.db.execute("DELETE FROM journal_tags WHERE entry_id = ?", (entry.id,))
            self._write_tags(entry.id, entry.tags)
        logger.debug("Journal entry %s updated", entry.id)
        return self.get(entry.id) or entry

    def update_body(self, entry_id: int, body: str) -> JournalEntry | None:
        """Replace an entry's text, validating it before it reaches storage."""
        current = self.get(entry_id)
        if current is None:
            return None
        validated = current.model_copy(update={"body": body})
        JournalEntry.model_validate(validated.model_dump())
        return self.save(validated)

    def set_milestone(self, entry_id: int, is_milestone: bool = True) -> bool:
        with self.db.transaction():
            self.db.execute(
                f"UPDATE {self.table} SET is_milestone = ? WHERE id = ?",  # noqa: S608
                (1 if is_milestone else 0, entry_id),
            )
        return self.get(entry_id) is not None

    def _write_tags(self, entry_id: int, tags: Iterable[str]) -> None:
        for tag in clean_tags(tags):
            self.db.execute(
                "INSERT OR IGNORE INTO journal_tags (entry_id, tag) VALUES (?, ?)",
                (entry_id, tag),
            )

    # ----------------------------------------------------------------- reads

    def get(self, entry_id: int) -> JournalEntry | None:
        row = self._row_by_id(entry_id)
        if row is None:
            return None
        return self._with_tags([JournalEntry.from_row(row)])[0]

    def list_recent(self, limit: int = 5) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY entry_date DESC, id DESC LIMIT ?",  # noqa: S608
            (max(1, limit),),
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_all(self) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} ORDER BY entry_date DESC, id DESC"  # noqa: S608
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_for_date(self, day: date) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE entry_date = ? ORDER BY id",  # noqa: S608
            (day.isoformat(),),
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_between(self, start: date, end: date) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE entry_date BETWEEN ? AND ? "  # noqa: S608
            "ORDER BY entry_date DESC, id DESC",
            (start.isoformat(), end.isoformat()),
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_milestones(self) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT * FROM {self.table} WHERE is_milestone = 1 "  # noqa: S608
            "ORDER BY entry_date DESC, id DESC"
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_with_tag(self, tag: str) -> list[JournalEntry]:
        rows = self.db.query_all(
            f"SELECT e.* FROM {self.table} e "  # noqa: S608
            "JOIN journal_tags t ON t.entry_id = e.id WHERE t.tag = ? "
            "ORDER BY e.entry_date DESC, e.id DESC",
            (tag,),
        )
        return self._with_tags([JournalEntry.from_row(row) for row in rows])

    def list_days(self) -> list[date]:
        """Every day that carries an entry, oldest first, one date per day."""
        rows = self.db.query_all(
            f"SELECT DISTINCT entry_date FROM {self.table} ORDER BY entry_date"  # noqa: S608
        )
        return [date.fromisoformat(str(row["entry_date"])) for row in rows]

    def latest(self) -> JournalEntry | None:
        entries = self.list_recent(limit=1)
        return entries[0] if entries else None

    def tag_counts(self) -> dict[str, int]:
        """Every tag in use, with how many entries carry it."""
        rows = self.db.query_all(
            "SELECT tag, COUNT(*) AS total FROM journal_tags "
            "GROUP BY tag ORDER BY total DESC, tag"
        )
        return {str(row["tag"]): int(row["total"]) for row in rows}

    def count_milestones(self) -> int:
        row = self.db.query_one(
            f"SELECT COUNT(*) AS total FROM {self.table} WHERE is_milestone = 1"  # noqa: S608
        )
        return int(row["total"]) if row else 0

    # ------------------------------------------------------------- internals

    def _with_tags(self, entries: Sequence[JournalEntry]) -> list[JournalEntry]:
        """Attach each entry's tags in one query rather than one per entry."""
        ids = [entry.id for entry in entries if entry.id is not None]
        if not ids:
            return list(entries)
        placeholders = ", ".join("?" for _ in ids)
        rows = self.db.query_all(
            f"SELECT entry_id, tag FROM journal_tags WHERE entry_id IN ({placeholders}) "  # noqa: S608
            "ORDER BY tag",
            tuple(ids),
        )
        by_entry: dict[int, list[str]] = {}
        for row in rows:
            by_entry.setdefault(int(row["entry_id"]), []).append(str(row["tag"]))
        return [
            entry.model_copy(update={"tags": tuple(by_entry.get(entry.id or -1, ()))})
            for entry in entries
        ]
