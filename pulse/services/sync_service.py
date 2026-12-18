"""Collecting local changes and applying the ones that arrive.

The protocol lives on the server; this is the half that touches the student's
own database, and its one absolute rule is that **a sync must never cost them a
record**. Everything here is written to fail by doing nothing rather than by
doing something partial:

* A whole batch applies inside one transaction. A sync that dies halfway leaves
  the database exactly as it was, and the next attempt starts again from the
  same cursor.
* A record whose references have not arrived yet is skipped and reported, never
  attached to whatever row happens to hold that id locally.
* The cursor only moves past records that actually applied.

References travel as uuids and are translated here. See
:mod:`pulse.data.sync_schema` for why.
"""

from __future__ import annotations

import json
import uuid as uuid_module
from dataclasses import dataclass, field
from typing import Any, Iterable

from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.sync_schema import APPLY_ORDER, BY_KIND, SYNC_TABLES, SyncTable

logger = get_logger(__name__)

#: Columns that describe the row's place in *this* database and never travel.
NEVER_SENT = frozenset({"id", "sync_uuid", "sync_updated_at"})

#: Most the client sends in one request. Matches the server's own limit.
PUSH_BATCH = 500


@dataclass(frozen=True, slots=True)
class OutgoingRecord:
    kind: str
    uuid: str
    payload: dict[str, Any] | None
    updated_at: str
    deleted: bool = False

    def as_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "uuid": self.uuid,
            "payload": self.payload,
            "updated_at": self.updated_at,
            "deleted": self.deleted,
        }


@dataclass(frozen=True, slots=True)
class ApplyResult:
    applied: int = 0
    deleted: int = 0
    skipped: list[tuple[str, str, str]] = field(default_factory=list)
    highest_revision: int = 0

    @property
    def total(self) -> int:
        return self.applied + self.deleted

    def describe(self) -> str:
        bits = []
        if self.applied:
            bits.append(f"{self.applied} record{'s' if self.applied != 1 else ''} updated")
        if self.deleted:
            bits.append(f"{self.deleted} removed")
        if self.skipped:
            bits.append(f"{len(self.skipped)} waiting on other records")
        return ", ".join(bits) if bits else "nothing new"


@dataclass(frozen=True, slots=True)
class SyncAccount:
    """What this computer remembers about the signed-in account."""

    server_url: str
    account_id: int | None
    email: str | None
    display_name: str | None
    refresh_token: str | None
    access_token: str | None
    access_expires_at: str | None
    revision: int
    last_sync_at: str | None
    last_error: str | None
    email_verified: bool = False
    guardian_consent_required: bool = False
    guardian_consent_given: bool = False

    @property
    def signed_in(self) -> bool:
        return bool(self.refresh_token and self.email)

    @property
    def can_sync(self) -> bool:
        """Signed in, confirmed, and approved if approval was needed."""
        if not (self.signed_in and self.email_verified):
            return False
        return self.guardian_consent_given or not self.guardian_consent_required

    @property
    def waiting_for(self) -> str:
        """Why syncing is not happening, in words, or empty if it is."""
        if not self.signed_in:
            return ""
        if not self.email_verified:
            return "your email address to be confirmed"
        if self.guardian_consent_required and not self.guardian_consent_given:
            return "a parent or guardian to approve the account"
        return ""


class SyncService:
    """Reads and writes the sync columns, the tombstones and the cursor."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    @property
    def _db(self):
        return self._data.db

    # --------------------------------------------------------- the account

    def account(self) -> SyncAccount | None:
        row = self._db.query_one("SELECT * FROM sync_account WHERE id = 1")
        if row is None:
            return None
        return SyncAccount(
            server_url=row["server_url"],
            account_id=row["account_id"],
            email=row["email"],
            display_name=row["display_name"],
            refresh_token=row["refresh_token"],
            access_token=row["access_token"],
            access_expires_at=row["access_expires_at"],
            revision=row["revision"],
            last_sync_at=row["last_sync_at"],
            last_error=row["last_error"],
            email_verified=bool(row["email_verified"]),
            guardian_consent_required=bool(row["guardian_consent_required"]),
            guardian_consent_given=bool(row["guardian_consent_given"]),
        )

    def remember_server(self, server_url: str) -> None:
        """Record which server to talk to, without signing in."""
        with self._db.transaction():
            self._db.execute(
                """
                INSERT INTO sync_account (id, server_url) VALUES (1, ?)
                ON CONFLICT (id) DO UPDATE SET server_url = excluded.server_url
                """,
                (server_url.rstrip("/"),),
            )

    def remember_sign_in(
        self,
        *,
        server_url: str,
        account: dict[str, Any],
        tokens: dict[str, Any],
        expires_at: str | None,
    ) -> None:
        with self._db.transaction():
            self._db.execute(
                """
                INSERT INTO sync_account
                    (id, server_url, account_id, email, display_name,
                     refresh_token, access_token, access_expires_at, last_error,
                     email_verified, guardian_consent_required,
                     guardian_consent_given)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET
                    server_url        = excluded.server_url,
                    account_id        = excluded.account_id,
                    email             = excluded.email,
                    display_name      = excluded.display_name,
                    refresh_token     = excluded.refresh_token,
                    access_token      = excluded.access_token,
                    access_expires_at = excluded.access_expires_at,
                    last_error        = NULL,
                    email_verified    = excluded.email_verified,
                    guardian_consent_required = excluded.guardian_consent_required,
                    guardian_consent_given    = excluded.guardian_consent_given
                """,
                (
                    server_url.rstrip("/"),
                    account.get("id"),
                    account.get("email"),
                    account.get("display_name"),
                    tokens.get("refresh_token"),
                    tokens.get("access_token"),
                    expires_at,
                    1 if account.get("email_verified") else 0,
                    1 if account.get("guardian_consent_required") else 0,
                    1 if account.get("guardian_consent_given") else 0,
                ),
            )

    def update_tokens(self, tokens: dict[str, Any], expires_at: str | None) -> None:
        with self._db.transaction():
            self._db.execute(
                """
                UPDATE sync_account
                SET access_token = ?, refresh_token = ?, access_expires_at = ?
                WHERE id = 1
                """,
                (tokens.get("access_token"), tokens.get("refresh_token"), expires_at),
            )

    def note_error(self, message: str | None) -> None:
        with self._db.transaction():
            self._db.execute(
                "UPDATE sync_account SET last_error = ? WHERE id = 1", (message,)
            )

    def note_sync(self, revision: int) -> None:
        with self._db.transaction():
            self._db.execute(
                """
                UPDATE sync_account
                SET revision = ?, last_sync_at = datetime('now'), last_error = NULL
                WHERE id = 1
                """,
                (revision,),
            )

    def sign_out(self, *, forget_server: bool = False) -> None:
        """Forget the tokens. The records stay exactly where they are.

        What is *not* cleared is as important as what is: the sync_uuid on
        every row survives, and so does the outbox, so signing back in to the
        same account resumes instead of re-uploading the whole history as
        though none of it had ever been sent.
        """
        with self._db.transaction():
            if forget_server:
                self._db.execute("DELETE FROM sync_account WHERE id = 1")
            else:
                self._db.execute(
                    """
                    UPDATE sync_account
                    SET account_id = NULL, email = NULL, display_name = NULL,
                        refresh_token = NULL, access_token = NULL,
                        access_expires_at = NULL, last_error = NULL
                    WHERE id = 1
                    """
                )

    def forget_everything_synced(self) -> None:
        """Queue every record again, as though none had ever been sent.

        Used when a *different* account signs in on this computer: the server's
        copy has nothing to do with these records, so all of them are news.
        """
        with self._db.transaction():
            self._db.execute("DELETE FROM sync_tombstones")
            for spec in SYNC_TABLES:
                self._db.execute(
                    f"""
                    INSERT OR IGNORE INTO sync_outbox (kind, uuid)
                    SELECT ?, sync_uuid FROM {spec.table} WHERE sync_uuid IS NOT NULL
                    """,
                    (spec.kind,),
                )
            self._db.execute("UPDATE sync_account SET revision = 0 WHERE id = 1")

    # ------------------------------------------------------ outgoing records

    def _uuid_for(self, kind: str, local_id: int | None) -> str | None:
        if local_id is None:
            return None
        spec = BY_KIND[kind]
        row = self._db.query_one(
            f"SELECT sync_uuid FROM {spec.table} WHERE id = ?", (local_id,)
        )
        return None if row is None else row["sync_uuid"]

    def _row_payload(self, spec: SyncTable, row: Any) -> dict[str, Any] | None:
        payload: dict[str, Any] = {}
        for column in row.keys():
            if column in NEVER_SENT or column in spec.local_only:
                continue
            if column in spec.references:
                referenced = self._uuid_for(spec.references[column], row[column])
                if row[column] is not None and referenced is None:
                    # The row it points at has gone. Send it with the link
                    # cleared rather than inventing one.
                    logger.debug(
                        "%s %s references a missing %s; sending without the link",
                        spec.kind, row["sync_uuid"], spec.references[column],
                    )
                payload[column] = referenced
            else:
                payload[column] = row[column]
        return payload

    def pending(self, *, limit: int = PUSH_BATCH) -> list[OutgoingRecord]:
        """Records this computer still has to send.

        Read from the outbox the triggers maintain, not from a comparison of
        timestamps: see the note on migration 13 for why a clock cannot answer
        this question.
        """
        out: list[OutgoingRecord] = []

        # Deletions first. A tombstone is cheap to send and the other computer
        # should stop showing a removed record as soon as it can.
        for row in self._db.query_all(
            "SELECT kind, uuid, deleted_at FROM sync_tombstones "
            "ORDER BY deleted_at, uuid LIMIT ?",
            (limit,),
        ):
            out.append(
                OutgoingRecord(
                    kind=row["kind"],
                    uuid=row["uuid"],
                    payload=None,
                    updated_at=row["deleted_at"],
                    deleted=True,
                )
            )
        if len(out) >= limit:
            return out[:limit]

        for spec in SYNC_TABLES:
            if len(out) >= limit:
                break
            rows = self._db.query_all(
                f"""
                SELECT t.* FROM sync_outbox AS o
                JOIN {spec.table} AS t ON t.sync_uuid = o.uuid
                WHERE o.kind = ?
                ORDER BY o.queued_at, t.id
                LIMIT ?
                """,
                (spec.kind, limit - len(out)),
            )
            for row in rows:
                out.append(
                    OutgoingRecord(
                        kind=spec.kind,
                        uuid=row["sync_uuid"],
                        payload=self._row_payload(spec, row),
                        updated_at=row["sync_updated_at"],
                        deleted=False,
                    )
                )
        return out

    def pending_count(self) -> int:
        """How many records are waiting, without building any of them."""
        queued = int(self._db.query_one("SELECT COUNT(*) AS n FROM sync_outbox")["n"])
        removed = int(
            self._db.query_one("SELECT COUNT(*) AS n FROM sync_tombstones")["n"]
        )
        return queued + removed

    def mark_pushed(self, records: Iterable[OutgoingRecord]) -> None:
        """Take confirmed records out of the outbox.

        Only what the server actually accepted is removed, so a record the
        server rejected stays queued and goes again next time.
        """
        with self._db.transaction():
            for record in records:
                if record.deleted:
                    self._db.execute(
                        "DELETE FROM sync_tombstones WHERE kind = ? AND uuid = ?",
                        (record.kind, record.uuid),
                    )
                else:
                    self._db.execute(
                        "DELETE FROM sync_outbox WHERE kind = ? AND uuid = ?",
                        (record.kind, record.uuid),
                    )

    # ------------------------------------------------------ incoming records

    def _local_id(self, kind: str, record_uuid: str | None) -> int | None:
        if not record_uuid:
            return None
        spec = BY_KIND[kind]
        row = self._db.query_one(
            f"SELECT id FROM {spec.table} WHERE sync_uuid = ?", (record_uuid,)
        )
        return None if row is None else int(row["id"])

    def _columns(self, table: str) -> list[str]:
        return [r["name"] for r in self._db.query_all(f"PRAGMA table_info({table})")]

    def apply(self, records: list[dict[str, Any]]) -> ApplyResult:
        """Write a pulled batch. All of it, or none of it."""
        applied = deleted = 0
        skipped: list[tuple[str, str, str]] = []
        highest = 0

        ordered = sorted(
            (r for r in records if r.get("kind") in BY_KIND),
            key=lambda r: (APPLY_ORDER.index(r["kind"]), r.get("revision", 0)),
        )
        unknown = {r.get("kind") for r in records} - set(BY_KIND)
        for kind in sorted(k for k in unknown if k):
            skipped.append((str(kind), "", "this version of PULSE does not know that record"))

        with self._db.transaction():
            for record in ordered:
                kind = record["kind"]
                spec = BY_KIND[kind]
                record_uuid = record.get("uuid") or ""
                revision = int(record.get("revision") or 0)

                if record.get("deleted"):
                    local_id = self._local_id(kind, record_uuid)
                    if local_id is not None:
                        self._db.execute(
                            f"DELETE FROM {spec.table} WHERE id = ?", (local_id,)
                        )
                        deleted += 1
                    # The delete trigger has just written a tombstone for a
                    # deletion the server already knows about. Clear it, or this
                    # computer would push the server's own news back at it.
                    self._db.execute(
                        "DELETE FROM sync_tombstones WHERE kind = ? AND uuid = ?",
                        (kind, record_uuid),
                    )
                    self._db.execute(
                        "DELETE FROM sync_outbox WHERE kind = ? AND uuid = ?",
                        (kind, record_uuid),
                    )
                    highest = max(highest, revision)
                    continue

                payload = record.get("payload")
                if not isinstance(payload, dict):
                    skipped.append((kind, record_uuid, "the payload was not a record"))
                    continue

                translated, missing = self._translate(spec, payload)
                if missing:
                    # Do not guess. A set attached to the wrong activity is
                    # worse than a set that arrives on the next sync.
                    skipped.append(
                        (kind, record_uuid, f"waiting for its {', '.join(missing)}")
                    )
                    continue

                if self._write(
                    spec, record_uuid, translated, record.get("updated_at") or ""
                ):
                    applied += 1
                highest = max(highest, revision)

        return ApplyResult(
            applied=applied, deleted=deleted, skipped=skipped, highest_revision=highest
        )

    def _translate(
        self, spec: SyncTable, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """Turn referenced uuids back into local ids."""
        known = set(self._columns(spec.table))
        out: dict[str, Any] = {}
        missing: list[str] = []
        for column, value in payload.items():
            if column in NEVER_SENT or column not in known:
                continue
            if column in spec.references:
                if value is None:
                    out[column] = None
                    continue
                local_id = self._local_id(spec.references[column], str(value))
                if local_id is None:
                    missing.append(spec.references[column].replace("_", " "))
                    continue
                out[column] = local_id
            else:
                out[column] = value
        return out, missing

    def _write(
        self, spec: SyncTable, record_uuid: str, values: dict[str, Any], changed_at: str
    ) -> bool:
        """Apply one record. Returns whether anything actually changed."""
        existing = self._db.query_one(
            f"SELECT * FROM {spec.table} WHERE sync_uuid = ?", (record_uuid,)
        )
        stamped = dict(values)
        stamped["sync_updated_at"] = changed_at or None

        changed = True
        if existing is None:
            stamped["sync_uuid"] = record_uuid
            columns = list(stamped)
            placeholders = ", ".join("?" for _ in columns)
            self._db.execute(
                f"INSERT INTO {spec.table} ({', '.join(columns)}) VALUES ({placeholders})",
                tuple(stamped[c] for c in columns),
            )
        elif any(existing[column] != stamped[column] for column in stamped):
            assignments = ", ".join(f"{c} = ?" for c in stamped)
            self._db.execute(
                f"UPDATE {spec.table} SET {assignments} WHERE id = ?",
                (*[stamped[c] for c in stamped], existing["id"]),
            )
        else:
            # The row already says exactly this. Writing it anyway would be an
            # UPDATE that changes nothing, and because it would leave
            # sync_updated_at untouched the update trigger's guard would read
            # it as an ordinary edit and queue the row to be sent back.
            #
            # It is also not something to report. A computer pulls back the
            # records it just pushed - the server cannot know which device
            # wrote them - and telling the student "received 12" when nothing
            # arrived is a count of the protocol talking to itself.
            changed = False

        # Belt and braces. The triggers are written to stand aside for a
        # record arriving from the server, but the cost of being wrong is an
        # endless echo between two computers, so what has just been applied is
        # taken out of the outbox regardless.
        self._db.execute(
            "DELETE FROM sync_outbox WHERE kind = ? AND uuid = ?",
            (spec.kind, record_uuid),
        )
        return changed

    # ----------------------------------------------------------- reporting

    def summary(self) -> dict[str, Any]:
        account = self.account()
        return {
            "signed_in": bool(account and account.signed_in),
            "email": account.email if account else None,
            "server": account.server_url if account else None,
            "revision": account.revision if account else 0,
            "last_sync_at": account.last_sync_at if account else None,
            "last_error": account.last_error if account else None,
            "waiting_to_send": self.pending_count(),
            "can_sync": bool(account and account.can_sync),
            "needs_verifying": bool(account and account.signed_in and not account.email_verified),
            "waiting_for": account.waiting_for if account else "",
        }
