"""The server's own database.

Plain sqlite3, like the desktop application, and for the same reason: the
schema is small enough to read in one sitting and an operator can inspect it
with the sqlite3 command line when something looks wrong.

Two decisions worth stating, because they are what keeps the promise that the
server never costs a student their work:

* Nothing here is the original. Every synced record is a copy of a row that
  still lives in the student's local file. If this database is lost, students
  reconnect and push again.
* A conflicting write is never discarded. When two computers edited the same
  record, the later edit wins the current value and the earlier one is kept in
  ``sync_conflicts``, where it can be read back. "Last write wins" is a rule
  for which value to serve, not permission to throw the other one away.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Sequence

SCHEMA_VERSION = 1

_SCHEMA: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS accounts (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        email               TEXT    NOT NULL UNIQUE,
        password_hash       TEXT    NOT NULL,
        display_name        TEXT    NOT NULL,
        birth_year          INTEGER NOT NULL,
        status              TEXT    NOT NULL DEFAULT 'active',
        email_verified_at   TEXT,
        guardian_email      TEXT,
        guardian_consent_at TEXT,
        created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at          TEXT    NOT NULL DEFAULT (datetime('now')),
        last_seen_at        TEXT,
        CHECK (length(trim(email)) > 0),
        CHECK (length(trim(display_name)) > 0),
        CHECK (status IN ('active', 'locked', 'closed'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_accounts_email ON accounts (email)",
    # ------------------------------------------------------------- sessions
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id            TEXT    PRIMARY KEY,
        account_id    INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
        family_id     TEXT    NOT NULL,
        fingerprint   TEXT    NOT NULL UNIQUE,
        device_label  TEXT,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        expires_at    TEXT    NOT NULL,
        last_used_at  TEXT,
        revoked_at    TEXT,
        revoked_cause TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_sessions_account ON sessions (account_id)",
    "CREATE INDEX IF NOT EXISTS ix_sessions_family ON sessions (family_id)",
    # ---------------------------------------------------------- link tokens
    """
    CREATE TABLE IF NOT EXISTS link_tokens (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id  INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
        purpose     TEXT    NOT NULL,
        fingerprint TEXT    NOT NULL UNIQUE,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        expires_at  TEXT    NOT NULL,
        used_at     TEXT,
        CHECK (purpose IN ('verify_email', 'reset_password', 'guardian_consent'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_link_account ON link_tokens (account_id, purpose)",
    # -------------------------------------------------------- login attempts
    """
    CREATE TABLE IF NOT EXISTS login_attempts (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        email       TEXT    NOT NULL,
        source      TEXT    NOT NULL DEFAULT '',
        succeeded   INTEGER NOT NULL DEFAULT 0,
        attempted_at TEXT   NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_attempts_email ON login_attempts (email, attempted_at)",
    "CREATE INDEX IF NOT EXISTS ix_attempts_source ON login_attempts (source, attempted_at)",
    # ------------------------------------------------------------ sync store
    """
    CREATE TABLE IF NOT EXISTS sync_state (
        account_id INTEGER PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
        revision   INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_records (
        account_id        INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
        kind              TEXT    NOT NULL,
        uuid              TEXT    NOT NULL,
        payload           TEXT,
        client_updated_at TEXT    NOT NULL,
        deleted           INTEGER NOT NULL DEFAULT 0,
        revision          INTEGER NOT NULL,
        device_label      TEXT,
        received_at       TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (account_id, kind, uuid)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_sync_revision ON sync_records (account_id, revision)",
    """
    CREATE TABLE IF NOT EXISTS sync_conflicts (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id        INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
        kind              TEXT    NOT NULL,
        uuid              TEXT    NOT NULL,
        payload           TEXT,
        client_updated_at TEXT    NOT NULL,
        device_label      TEXT,
        lost_at           TEXT    NOT NULL DEFAULT (datetime('now')),
        reason            TEXT    NOT NULL DEFAULT 'older'
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_conflicts_account ON sync_conflicts (account_id, kind, uuid)",
    # ------------------------------------------------------- google sign-in
    # One row per sign-in attempt. `state` ties Google's callback back to the
    # request that began it; `code` is what the desktop application swaps for
    # real tokens, once, within a couple of minutes.
    """
    CREATE TABLE IF NOT EXISTS google_sign_ins (
        state        TEXT PRIMARY KEY,
        redirect_uri TEXT NOT NULL,
        code         TEXT UNIQUE,
        email        TEXT,
        display_name TEXT,
        subject      TEXT,
        account_id   INTEGER REFERENCES accounts (id) ON DELETE CASCADE,
        needs_profile INTEGER NOT NULL DEFAULT 0,
        created_at   TEXT NOT NULL DEFAULT (datetime('now')),
        used_at      TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_google_code ON google_sign_ins (code)",
    # -------------------------------------------------------------- feedback
    """
    CREATE TABLE IF NOT EXISTS telemetry_events (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id     INTEGER REFERENCES accounts (id) ON DELETE SET NULL,
        install_id     TEXT    NOT NULL,
        kind           TEXT    NOT NULL,
        app_version    TEXT    NOT NULL,
        platform       TEXT    NOT NULL,
        schema_version INTEGER,
        payload        TEXT,
        occurred_at    TEXT,
        received_at    TEXT    NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_events_kind ON telemetry_events (kind, received_at)",
    "CREATE INDEX IF NOT EXISTS ix_events_install ON telemetry_events (install_id)",
    """
    CREATE TABLE IF NOT EXISTS feedback_messages (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        account_id  INTEGER REFERENCES accounts (id) ON DELETE SET NULL,
        install_id  TEXT    NOT NULL,
        rating      INTEGER,
        category    TEXT,
        message     TEXT    NOT NULL,
        contact     TEXT,
        app_version TEXT    NOT NULL,
        platform    TEXT    NOT NULL,
        received_at TEXT    NOT NULL DEFAULT (datetime('now')),
        handled_at  TEXT,
        CHECK (length(trim(message)) > 0),
        CHECK (rating IS NULL OR rating BETWEEN 1 AND 5)
    )
    """,
)


class StorageError(RuntimeError):
    """A database call failed."""


@dataclass(frozen=True, slots=True)
class Account:
    id: int
    email: str
    password_hash: str
    display_name: str
    birth_year: int
    status: str
    email_verified_at: str | None
    guardian_email: str | None
    guardian_consent_at: str | None
    created_at: str
    last_seen_at: str | None

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def is_active(self) -> bool:
        return self.status == "active"


class Store:
    """The server's connection, pragmas and query helpers."""

    def __init__(self, path: Path | str) -> None:
        self._path = path
        self._connection: sqlite3.Connection | None = None

    # ------------------------------------------------------------- lifecycle

    def connect(self) -> sqlite3.Connection:
        if self._connection is not None:
            return self._connection
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            self._path, timeout=10.0, isolation_level=None, check_same_thread=False
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA busy_timeout = 10000")
        self._connection = connection
        return connection

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def create_schema(self) -> None:
        connection = self.connect()
        with self.transaction():
            for statement in _SCHEMA:
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        in_transaction = connection.in_transaction
        if not in_transaction:
            connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except Exception:
            if not in_transaction:
                connection.execute("ROLLBACK")
            raise
        else:
            if not in_transaction:
                connection.execute("COMMIT")

    # --------------------------------------------------------------- helpers

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        try:
            return self.connect().execute(sql, params)
        except sqlite3.Error as exc:
            raise StorageError(str(exc)) from exc

    def one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        return self.execute(sql, params).fetchone()

    def all(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return self.execute(sql, params).fetchall()

    def scalar(self, sql: str, params: Sequence[Any] = ()) -> Any:
        row = self.one(sql, params)
        return None if row is None else row[0]


def row_to_account(row: sqlite3.Row | None) -> Account | None:
    if row is None:
        return None
    return Account(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        display_name=row["display_name"],
        birth_year=row["birth_year"],
        status=row["status"],
        email_verified_at=row["email_verified_at"],
        guardian_email=row["guardian_email"],
        guardian_consent_at=row["guardian_consent_at"],
        created_at=row["created_at"],
        last_seen_at=row["last_seen_at"],
    )


def dumps(payload: Any) -> str:
    """Compact, stable JSON for a stored payload."""
    return json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str)


def loads(raw: str | None) -> Any:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None
