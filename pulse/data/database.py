"""SQLite connection and transaction management.

The application keeps exactly one :class:`Database` instance alive for the
lifetime of the process. It owns a single connection, configures the pragmas
the application relies on, and exposes small query helpers plus a nestable
``transaction()`` context manager.

Design notes
------------
* ``isolation_level=None`` turns off Python's implicit transaction handling so
  transaction boundaries are explicit and visible in the code.
* Nested ``transaction()`` blocks use ``SAVEPOINT`` so a service can compose
  repository calls without caring whether a transaction is already open.
* Every ``sqlite3.Error`` is wrapped in :class:`~pulse.core.errors.DatabaseError`
  so the UI layer never sees a storage-specific exception type.
* The connection is shared with the one background thread the interface uses
  for the account server, and every statement and transaction is serialised by
  a re-entrant lock. SQLite itself is built for this; Python's
  ``check_same_thread`` guard is what had to be lifted, and the lock is what
  replaces it. Transactions hold the lock for their whole span, so two threads
  can never interleave inside one. No network call is ever made inside a
  transaction, which is what keeps that from blocking the interface.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from pulse.core.errors import DatabaseError
from pulse.core.logging_setup import get_logger

logger = get_logger(__name__)

MEMORY_PATH = ":memory:"

Params = Sequence[Any] | Mapping[str, Any]


class Database:
    """Owns the application's SQLite connection.

    Parameters
    ----------
    path:
        Database file, or ``":memory:"`` for a transient database (tests).
    timeout:
        Seconds to wait for a write lock before raising.
    enable_foreign_keys:
        Enforce declared foreign keys (SQLite defaults to *off*).
    """

    def __init__(
        self,
        path: Path | str,
        *,
        timeout: float = 5.0,
        enable_foreign_keys: bool = True,
    ) -> None:
        self._path = path if path == MEMORY_PATH else Path(path)
        self._timeout = timeout
        self._enable_foreign_keys = enable_foreign_keys
        self._connection: sqlite3.Connection | None = None
        self._savepoint_depth = 0
        self._revision = 0
        # Re-entrant: a transaction holds it while repository calls nested
        # inside take it again.
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ setup

    @property
    def path(self) -> Path | str:
        return self._path

    @property
    def is_memory(self) -> bool:
        return self._path == MEMORY_PATH

    @property
    def is_connected(self) -> bool:
        return self._connection is not None

    def connect(self) -> sqlite3.Connection:
        """Open the connection if needed and return it."""
        if self._connection is not None:
            return self._connection

        if not self.is_memory:
            assert isinstance(self._path, Path)
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise DatabaseError(
                    "Pulse could not create its data folder.",
                    detail=f"{self._path.parent}: {exc}",
                ) from exc

        try:
            connection = sqlite3.connect(
                str(self._path),
                timeout=self._timeout,
                isolation_level=None,
                detect_types=0,
                # Safe because every use goes through self._lock. Without this
                # the interface's background thread cannot read or write at
                # all, and a sign-in fails with "a database operation failed".
                check_same_thread=False,
            )
        except sqlite3.Error as exc:
            raise DatabaseError(
                "Pulse could not open its database file.",
                detail=f"{self._path}: {exc}",
            ) from exc

        connection.row_factory = sqlite3.Row
        self._connection = connection
        self._apply_pragmas(connection)
        logger.info("Database connected: %s", self._path)
        return connection

    def _apply_pragmas(self, connection: sqlite3.Connection) -> None:
        pragmas = ["PRAGMA busy_timeout = 5000", "PRAGMA synchronous = NORMAL"]
        if self._enable_foreign_keys:
            pragmas.append("PRAGMA foreign_keys = ON")
        if not self.is_memory:
            # Write-ahead logging keeps reads fast while a write is in flight.
            pragmas.append("PRAGMA journal_mode = WAL")
        for pragma in pragmas:
            try:
                connection.execute(pragma)
            except sqlite3.Error as exc:  # pragma: no cover - filesystem specific
                logger.warning("Pragma failed (%s): %s", pragma, exc)

    @property
    def connection(self) -> sqlite3.Connection:
        """The live connection, opening it on first use."""
        return self.connect()

    def close(self) -> None:
        """Commit nothing, release the connection, and stay reusable."""
        if self._connection is None:
            return
        try:
            self._connection.close()
        except sqlite3.Error as exc:  # pragma: no cover - rare
            logger.warning("Error while closing the database: %s", exc)
        finally:
            self._connection = None
            self._savepoint_depth = 0
            logger.info("Database closed: %s", self._path)

    def __enter__(self) -> "Database":
        self.connect()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # ----------------------------------------------------------- transactions

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block inside a transaction, rolling back on any exception.

        Nested use is safe: inner blocks become savepoints.
        """
        connection = self.connection
        # Held for the whole transaction, so the other thread cannot slip a
        # statement between this BEGIN and its COMMIT.
        self._lock.acquire()
        depth = self._savepoint_depth
        name = f"pulse_sp_{depth}"
        try:
            if depth == 0:
                connection.execute("BEGIN")
            else:
                connection.execute(f"SAVEPOINT {name}")
        except sqlite3.Error as exc:
            self._lock.release()
            raise DatabaseError("Could not start a database transaction.", detail=str(exc)) from exc

        self._savepoint_depth = depth + 1
        try:
            yield connection
        except BaseException:
            self._savepoint_depth = depth
            try:
                if depth == 0:
                    connection.execute("ROLLBACK")
                else:
                    connection.execute(f"ROLLBACK TO {name}")
                    connection.execute(f"RELEASE {name}")
            except sqlite3.Error as exc:  # pragma: no cover - rollback of a dead conn
                logger.error("Rollback failed: %s", exc)
            finally:
                self._lock.release()
            raise
        else:
            self._savepoint_depth = depth
            try:
                if depth == 0:
                    connection.execute("COMMIT")
                else:
                    connection.execute(f"RELEASE {name}")
            except sqlite3.Error as exc:
                raise DatabaseError(
                    "Pulse could not save your changes.", detail=str(exc)
                ) from exc
            finally:
                self._lock.release()

    # --------------------------------------------------------------- queries

    @property
    def revision(self) -> int:
        """How many statements have changed this database since it opened.

        The interface uses it to tell whether a page it has already drawn is
        still true: nothing has been written, so nothing needs re-reading.
        It counts writes rather than identifying them, so it can only ever
        cause a page to re-read when it did not have to - never the reverse.
        """
        return self._revision

    def _note_write(self, sql: str) -> None:
        head = sql.lstrip()[:6].upper()
        if head.startswith(("INSERT", "UPDATE", "DELETE", "REPLAC", "CREATE", "DROP", "ALTER")):
            self._revision += 1

    def execute(self, sql: str, params: Params = ()) -> sqlite3.Cursor:
        """Execute a statement, wrapping storage errors."""
        try:
            with self._lock:
                self._note_write(sql)
                return self.connection.execute(sql, params)
        except sqlite3.Error as exc:
            raise DatabaseError(
                "A database operation failed.",
                detail=f"{_first_line(sql)}: {exc}",
            ) from exc

    def executemany(self, sql: str, seq_params: Sequence[Params]) -> sqlite3.Cursor:
        try:
            with self._lock:
                self._note_write(sql)
                return self.connection.executemany(sql, seq_params)
        except sqlite3.Error as exc:
            raise DatabaseError(
                "A bulk database operation failed.",
                detail=f"{_first_line(sql)}: {exc}",
            ) from exc

    def executescript(self, script: str) -> None:
        try:
            with self._lock:
                self._revision += 1
                self.connection.executescript(script)
        except sqlite3.Error as exc:
            raise DatabaseError("A database script failed.", detail=str(exc)) from exc

    def query_all(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        return self.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        return self.execute(sql, params).fetchone()

    def query_scalar(self, sql: str, params: Params = (), default: Any = None) -> Any:
        row = self.query_one(sql, params)
        if row is None or len(row) == 0:
            return default
        value = row[0]
        return default if value is None else value

    def insert(self, table: str, values: Mapping[str, Any]) -> int:
        """Insert one row and return its ``rowid``."""
        if not values:
            raise DatabaseError("Cannot insert a row with no values.")
        columns = ", ".join(values)
        placeholders = ", ".join(f":{key}" for key in values)
        cursor = self.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",  # noqa: S608
            dict(values),
        )
        return int(cursor.lastrowid or 0)

    # -------------------------------------------------------------- metadata

    @property
    def schema_version(self) -> int:
        """SQLite's ``user_version``, used as the application schema version."""
        return int(self.query_scalar("PRAGMA user_version", default=0) or 0)

    def set_schema_version(self, version: int) -> None:
        if version < 0:
            raise DatabaseError("Schema version cannot be negative.")
        # PRAGMA does not accept bound parameters; the value is a validated int.
        self.execute(f"PRAGMA user_version = {int(version)}")

    def table_names(self) -> list[str]:
        rows = self.query_all(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [str(row["name"]) for row in rows]

    def table_exists(self, name: str) -> bool:
        return (
            self.query_one(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (name,),
            )
            is not None
        )

    def column_names(self, table: str) -> list[str]:
        return [str(row["name"]) for row in self.query_all(f"PRAGMA table_info({table})")]

    def row_count(self, table: str) -> int:
        return int(self.query_scalar(f"SELECT COUNT(*) FROM {table}", default=0) or 0)  # noqa: S608

    def file_size_bytes(self) -> int:
        """Size of the database file on disk (0 for an in-memory database)."""
        if self.is_memory or not isinstance(self._path, Path):
            return 0
        try:
            return self._path.stat().st_size
        except OSError:
            return 0

    def integrity_check(self) -> bool:
        return str(self.query_scalar("PRAGMA integrity_check", default="")).lower() == "ok"

    def vacuum(self) -> None:
        """Compact the database file. Must not run inside a transaction."""
        if self._savepoint_depth:
            raise DatabaseError("Cannot compact the database inside a transaction.")
        self.execute("VACUUM")


def _first_line(sql: str) -> str:
    return " ".join(sql.strip().split())[:120]
