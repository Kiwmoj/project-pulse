"""Shared repository behaviour."""

from __future__ import annotations

import sqlite3
from typing import ClassVar

from pulse.core.errors import RecordNotFoundError
from pulse.core.logging_setup import get_logger
from pulse.data.database import Database

logger = get_logger(__name__)


class BaseRepository:
    """Common CRUD helpers for a single-table repository.

    Subclasses set :attr:`table` and add the queries that are meaningful for
    their entity. Identifier-based helpers live here because they are identical
    everywhere.
    """

    table: ClassVar[str] = ""

    def __init__(self, db: Database) -> None:
        if not self.table:
            raise ValueError(f"{type(self).__name__} must define a table name")
        self.db = db

    # ------------------------------------------------------------- utilities

    def count(self) -> int:
        """Number of rows in the table."""
        return self.db.row_count(self.table)

    def exists(self, record_id: int) -> bool:
        return (
            self.db.query_one(
                f"SELECT 1 FROM {self.table} WHERE id = ?",  # noqa: S608
                (record_id,),
            )
            is not None
        )

    def delete(self, record_id: int) -> bool:
        """Delete one row. Returns ``False`` if it was not there."""
        with self.db.transaction():
            cursor = self.db.execute(
                f"DELETE FROM {self.table} WHERE id = ?",  # noqa: S608
                (record_id,),
            )
        return cursor.rowcount > 0

    def update_columns(self, record_id: int, values: dict[str, object]) -> bool:
        """Write ``values`` onto one row. Returns ``False`` if it is not there.

        Column names come from the model's own field names, never from user
        input, so building the assignment list here is safe.
        """
        if not values:
            return False
        assignments = ", ".join(f"{column} = ?" for column in values)
        with self.db.transaction():
            cursor = self.db.execute(
                f"UPDATE {self.table} SET {assignments} WHERE id = ?",  # noqa: S608
                (*values.values(), record_id),
            )
        return cursor.rowcount > 0

    def require_delete(self, record_id: int) -> None:
        """Delete one row, raising if it does not exist."""
        if not self.delete(record_id):
            raise RecordNotFoundError(
                "That record no longer exists.",
                detail=f"{self.table} id={record_id}",
            )

    def clear(self) -> int:
        """Delete every row. Returns the number removed."""
        with self.db.transaction():
            cursor = self.db.execute(f"DELETE FROM {self.table}")  # noqa: S608
        return cursor.rowcount

    def _row_by_id(self, record_id: int) -> sqlite3.Row | None:
        return self.db.query_one(
            f"SELECT * FROM {self.table} WHERE id = ?",  # noqa: S608
            (record_id,),
        )
