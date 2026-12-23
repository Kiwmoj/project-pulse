"""Syncing a student's records between their computers.

The model is deliberately dull, because sync is where data goes missing and
clever schemes are how it happens.

Every syncable row carries a ``uuid`` the client generates and an
``updated_at`` the client sets. The server keeps one row per
``(account, kind, uuid)`` and a per-account ``revision`` counter that goes up
by one on every accepted write. A client remembers the highest revision it has
seen and asks for everything above it. That is the whole protocol.

When two computers edited the same record, the later ``updated_at`` wins the
current value. The rule that keeps this honest is that **the loser is kept**:
whichever value did not win is written to ``sync_conflicts`` with the device
that sent it, so "last write wins" decides what to serve and never decides
what to destroy. A student who edited the same session on two machines can be
shown both - and a push that displaced one says so in its answer, so the
client can tell them rather than waiting to be asked.

Deletes travel as tombstones - the row stays with ``deleted = 1`` - because a
delete that is merely an absence cannot be told from a record the other
computer has not uploaded yet, and guessing wrong resurrects deleted data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from pulse_server.errors import ValidationFailed
from pulse_server.storage import Store, dumps, loads

# Only these kinds may be synced. A whitelist, so a client bug cannot turn the
# server into storage for arbitrary blobs, and so adding a kind is a decision
# somebody makes on purpose.
# This list is the client's pulse.data.sync_schema.SYNCED_KINDS. The two are
# checked against each other by the tests: a kind the client sends and the
# server does not know is a sync that fails at the last step, after the student
# has already been told it is working.
#
# "setting" is deliberately absent. Preferences hold the window position and
# the chosen theme, which belong to the computer rather than the student, and
# copying them moves one machine's window onto another machine's screen.
SYNCABLE_KINDS: frozenset[str] = frozenset(
    {
        "achievement",
        "activity",
        "assessment",
        "checkin",
        "exercise",
        "exercise_set",
        "focus_session",
        "journal_entry",
        "journal_tag",
        "profile",
        "quest",
        "quest_progress",
        "schedule_block",
        "workout",
        "workout_exercise",
        "xp_event",
    }
)

MAX_RECORDS_PER_PUSH = 500
MAX_PAYLOAD_BYTES = 64 * 1024
MAX_PULL = 500


@dataclass(frozen=True, slots=True)
class IncomingRecord:
    kind: str
    uuid: str
    payload: Any
    updated_at: str
    deleted: bool = False


@dataclass(frozen=True, slots=True)
class RecordOutcome:
    uuid: str
    kind: str
    status: str  # stored | unchanged | rejected_older
    revision: int | None = None
    replaced: bool = False
    """This write displaced another computer's value, which was kept.

    Separate from ``status``, which stays ``stored``: the record *was* stored,
    and the push succeeded. What this adds is that something was pushed out of
    the way to make room for it. Without it the client has no way of knowing -
    the losing value is on the server, and nothing in the response mentioned
    it - so the student was only told by going and looking.
    """


@dataclass(frozen=True, slots=True)
class PushResult:
    revision: int
    outcomes: list[RecordOutcome] = field(default_factory=list)

    @property
    def stored(self) -> int:
        return sum(1 for o in self.outcomes if o.status == "stored")

    @property
    def rejected(self) -> int:
        return sum(1 for o in self.outcomes if o.status == "rejected_older")

    @property
    def replaced(self) -> int:
        """How many of these writes displaced another computer's value."""
        return sum(1 for o in self.outcomes if o.replaced)


@dataclass(frozen=True, slots=True)
class PullResult:
    revision: int
    records: list[dict[str, Any]]
    more: bool


class SyncStore:
    """Reads and writes the server's copy of a student's records."""

    def __init__(self, store: Store) -> None:
        self.store = store

    # ------------------------------------------------------------- revision

    def revision(self, account_id: int) -> int:
        value = self.store.scalar(
            "SELECT revision FROM sync_state WHERE account_id = ?", (account_id,)
        )
        if value is None:
            self.store.execute(
                "INSERT OR IGNORE INTO sync_state (account_id, revision) VALUES (?, 0)",
                (account_id,),
            )
            return 0
        return int(value)

    # ----------------------------------------------------------- validation

    @staticmethod
    def validate(record: IncomingRecord) -> None:
        if record.kind not in SYNCABLE_KINDS:
            raise ValidationFailed(
                f"{record.kind!r} is not a kind of record this server stores.",
                code="unknown_kind",
            )
        if not record.uuid or len(record.uuid) > 64:
            raise ValidationFailed(
                "Every record needs an id of its own, up to 64 characters.",
                code="bad_uuid",
            )
        if not record.updated_at:
            raise ValidationFailed(
                "Every record needs the time it was last changed.",
                code="bad_updated_at",
            )
        if not record.deleted:
            if record.payload is None:
                raise ValidationFailed(
                    "A record that is not a deletion needs a payload.",
                    code="empty_payload",
                )
            if len(dumps(record.payload).encode("utf-8")) > MAX_PAYLOAD_BYTES:
                raise ValidationFailed(
                    f"That record is larger than {MAX_PAYLOAD_BYTES // 1024} KB.",
                    code="payload_too_large",
                )

    # ----------------------------------------------------------------- push

    def push(
        self,
        account_id: int,
        records: Iterable[IncomingRecord],
        *,
        device_label: str = "",
    ) -> PushResult:
        batch = list(records)
        if len(batch) > MAX_RECORDS_PER_PUSH:
            raise ValidationFailed(
                f"Send at most {MAX_RECORDS_PER_PUSH} records at a time; "
                f"that was {len(batch)}.",
                code="batch_too_large",
            )
        for record in batch:
            self.validate(record)

        device = (device_label or "")[:120]
        outcomes: list[RecordOutcome] = []

        with self.store.transaction() as connection:
            revision = self.revision(account_id)
            for record in batch:
                existing = connection.execute(
                    """
                    SELECT payload, client_updated_at, deleted, device_label
                    FROM sync_records
                    WHERE account_id = ? AND kind = ? AND uuid = ?
                    """,
                    (account_id, record.kind, record.uuid),
                ).fetchone()
                displaced = False

                if existing is not None:
                    if record.updated_at < existing["client_updated_at"]:
                        # The incoming edit is older than what we hold. Keep
                        # ours, keep theirs where it can be read back.
                        connection.execute(
                            """
                            INSERT INTO sync_conflicts
                                (account_id, kind, uuid, payload, client_updated_at,
                                 device_label, reason)
                            VALUES (?, ?, ?, ?, ?, ?, 'older')
                            """,
                            (
                                account_id,
                                record.kind,
                                record.uuid,
                                None if record.deleted else dumps(record.payload),
                                record.updated_at,
                                device,
                            ),
                        )
                        outcomes.append(
                            RecordOutcome(record.uuid, record.kind, "rejected_older")
                        )
                        continue

                    same_payload = existing["payload"] == (
                        None if record.deleted else dumps(record.payload)
                    )
                    if (
                        record.updated_at == existing["client_updated_at"]
                        and same_payload
                        and bool(existing["deleted"]) == record.deleted
                    ):
                        outcomes.append(
                            RecordOutcome(record.uuid, record.kind, "unchanged")
                        )
                        continue

                    if (
                        not same_payload
                        and existing["device_label"]
                        and existing["device_label"] != device
                    ):
                        # A different computer's value is being replaced. Keep
                        # it: the student may want to see what it said, and
                        # say so in the answer so they are told rather than
                        # left to find out.
                        displaced = True
                        connection.execute(
                            """
                            INSERT INTO sync_conflicts
                                (account_id, kind, uuid, payload, client_updated_at,
                                 device_label, reason)
                            VALUES (?, ?, ?, ?, ?, ?, 'overwritten')
                            """,
                            (
                                account_id,
                                record.kind,
                                record.uuid,
                                existing["payload"],
                                existing["client_updated_at"],
                                existing["device_label"],
                            ),
                        )

                revision += 1
                connection.execute(
                    """
                    INSERT INTO sync_records
                        (account_id, kind, uuid, payload, client_updated_at,
                         deleted, revision, device_label, received_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                    ON CONFLICT (account_id, kind, uuid) DO UPDATE SET
                        payload = excluded.payload,
                        client_updated_at = excluded.client_updated_at,
                        deleted = excluded.deleted,
                        revision = excluded.revision,
                        device_label = excluded.device_label,
                        received_at = excluded.received_at
                    """,
                    (
                        account_id,
                        record.kind,
                        record.uuid,
                        None if record.deleted else dumps(record.payload),
                        record.updated_at,
                        1 if record.deleted else 0,
                        revision,
                        device,
                    ),
                )
                outcomes.append(
                    RecordOutcome(
                        record.uuid,
                        record.kind,
                        "stored",
                        revision,
                        replaced=displaced,
                    )
                )

            connection.execute(
                """
                UPDATE sync_state SET revision = ?, updated_at = datetime('now')
                WHERE account_id = ?
                """,
                (revision, account_id),
            )

        return PushResult(revision=revision, outcomes=outcomes)

    # ----------------------------------------------------------------- pull

    def pull(
        self, account_id: int, *, since: int = 0, limit: int = MAX_PULL
    ) -> PullResult:
        if since < 0:
            raise ValidationFailed("`since` cannot be negative.", code="bad_cursor")
        capped = max(1, min(int(limit), MAX_PULL))
        rows = self.store.all(
            """
            SELECT kind, uuid, payload, client_updated_at, deleted, revision
            FROM sync_records
            WHERE account_id = ? AND revision > ?
            ORDER BY revision
            LIMIT ?
            """,
            (account_id, since, capped + 1),
        )
        more = len(rows) > capped
        rows = rows[:capped]
        records = [
            {
                "kind": row["kind"],
                "uuid": row["uuid"],
                "payload": loads(row["payload"]),
                "updated_at": row["client_updated_at"],
                "deleted": bool(row["deleted"]),
                "revision": row["revision"],
            }
            for row in rows
        ]
        highest = records[-1]["revision"] if records else since
        return PullResult(revision=highest, records=records, more=more)

    # ------------------------------------------------------------ conflicts

    def conflicts(self, account_id: int, *, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.store.all(
            """
            SELECT id, kind, uuid, payload, client_updated_at, device_label,
                   lost_at, reason
            FROM sync_conflicts
            WHERE account_id = ?
            ORDER BY lost_at DESC, id DESC
            LIMIT ?
            """,
            (account_id, max(1, min(int(limit), 500))),
        )
        return [
            {
                "id": row["id"],
                "kind": row["kind"],
                "uuid": row["uuid"],
                "payload": loads(row["payload"]),
                "updated_at": row["client_updated_at"],
                "device": row["device_label"],
                "lost_at": row["lost_at"],
                "reason": row["reason"],
            }
            for row in rows
        ]

    def summary(self, account_id: int) -> dict[str, Any]:
        kinds = {
            row["kind"]: row["n"]
            for row in self.store.all(
                """
                SELECT kind, COUNT(*) AS n FROM sync_records
                WHERE account_id = ? AND deleted = 0
                GROUP BY kind ORDER BY kind
                """,
                (account_id,),
            )
        }
        return {
            "revision": self.revision(account_id),
            "records": sum(kinds.values()),
            "by_kind": kinds,
            "tombstones": int(
                self.store.scalar(
                    "SELECT COUNT(*) FROM sync_records WHERE account_id = ? AND deleted = 1",
                    (account_id,),
                )
                or 0
            ),
            "conflicts": int(
                self.store.scalar(
                    "SELECT COUNT(*) FROM sync_conflicts WHERE account_id = ?",
                    (account_id,),
                )
                or 0
            ),
        }
