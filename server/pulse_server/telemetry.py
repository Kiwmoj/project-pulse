"""Usage reports and written feedback.

This is the part of the server that exists so the people building PULSE learn
when it breaks, and it is the part most able to do harm, because its users are
mostly minors. Three rules hold it in shape:

* **The event kinds are a fixed list and so are their fields.** A client bug
  cannot ship a journal entry to the analytics table, because a payload key
  that is not declared for that kind is dropped before it is stored.
* **No free text except what somebody typed to send.** Automatic reports carry
  counts, durations, versions and error *types*. A student's written feedback
  is free text, because they wrote it deliberately, read it, and pressed send.
* **An install is a random id, not a person.** Reports carry ``install_id``,
  which the desktop application generates and can reset. The account id is
  attached only when the student is signed in, and is cleared if the account
  is ever closed.

None of that makes collection lawful on its own. Disclosure in the application
and a way to turn it off are the other half, and they live in the client.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from pulse_server.errors import ValidationFailed
from pulse_server.storage import Store, dumps, loads

MAX_EVENTS_PER_BATCH = 200
MAX_MESSAGE_CHARS = 4000
MAX_FIELD_CHARS = 200

# Every event kind the server accepts, and the fields it is allowed to carry.
# Anything else in the payload is dropped. Keeping this here rather than in the
# client means a client that starts sending more cannot widen what is kept.
EVENT_FIELDS: dict[str, frozenset[str]] = {
    "app_started": frozenset({"cold_start_ms", "schema_version", "first_run"}),
    "app_closed": frozenset({"session_seconds", "pages_visited"}),
    "page_viewed": frozenset({"page", "draw_ms"}),
    "feature_used": frozenset({"feature", "count"}),
    "record_counts": frozenset(
        {"activities", "workouts", "exercises", "sets", "journal", "checkins"}
    ),
    "slow_operation": frozenset({"operation", "duration_ms"}),
    "error": frozenset({"error_type", "where", "handled"}),
    "crash": frozenset({"error_type", "where"}),
}

# Values a payload field may hold. No nested structures: nothing a student
# typed can hide inside an integer.
_ALLOWED_TYPES = (bool, int, float, str)

# Page and feature names come from the client, so they are matched against a
# shape rather than trusted: lower-case identifiers only.
_NAME_SHAPE = re.compile(r"^[a-z0-9_.\-]{1,64}$")

CATEGORIES = frozenset({"bug", "idea", "confusing", "praise", "other"})


@dataclass(frozen=True, slots=True)
class IncomingEvent:
    kind: str
    payload: dict[str, Any]
    occurred_at: str | None = None


@dataclass(frozen=True, slots=True)
class ClientInfo:
    install_id: str
    app_version: str
    platform: str
    schema_version: int | None = None


def _clean_install_id(value: str) -> str:
    cleaned = (value or "").strip()
    if not _NAME_SHAPE.match(cleaned.replace("-", "").lower() or "x") or len(cleaned) > 64:
        raise ValidationFailed(
            "The install id must be up to 64 plain characters.", code="bad_install_id"
        )
    if len(cleaned) < 8:
        raise ValidationFailed(
            "The install id is too short to be a generated one.", code="bad_install_id"
        )
    return cleaned


def clean_payload(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Keep only the declared fields, with values of a shape we allow."""
    allowed = EVENT_FIELDS.get(kind)
    if allowed is None:
        raise ValidationFailed(
            f"{kind!r} is not an event this server records.", code="unknown_event"
        )
    kept: dict[str, Any] = {}
    for key, value in (payload or {}).items():
        if key not in allowed:
            continue
        if value is None or not isinstance(value, _ALLOWED_TYPES):
            continue
        if isinstance(value, str):
            trimmed = value.strip()[:MAX_FIELD_CHARS]
            # Free-form strings are only allowed where they name something in
            # the application, never where they could carry what a student
            # wrote. error_type is a class name; page and feature are keys.
            if key in {"page", "feature", "operation", "where", "error_type"}:
                if not _NAME_SHAPE.match(trimmed.lower()):
                    continue
            kept[key] = trimmed
        else:
            kept[key] = value
    return kept


class Telemetry:
    """Writes usage reports and feedback, and reads them back as a digest."""

    def __init__(self, store: Store) -> None:
        self.store = store

    # --------------------------------------------------------------- intake

    def record_events(
        self,
        events: Iterable[IncomingEvent],
        *,
        client: ClientInfo,
        account_id: int | None = None,
    ) -> int:
        batch = list(events)
        if not batch:
            return 0
        if len(batch) > MAX_EVENTS_PER_BATCH:
            raise ValidationFailed(
                f"Send at most {MAX_EVENTS_PER_BATCH} events at a time.",
                code="batch_too_large",
            )
        install = _clean_install_id(client.install_id)
        version = (client.app_version or "")[:32] or "unknown"
        platform = (client.platform or "")[:32] or "unknown"

        rows = []
        for event in batch:
            payload = clean_payload(event.kind, event.payload)
            rows.append(
                (
                    account_id,
                    install,
                    event.kind,
                    version,
                    platform,
                    client.schema_version,
                    dumps(payload),
                    (event.occurred_at or None),
                )
            )
        with self.store.transaction() as connection:
            connection.executemany(
                """
                INSERT INTO telemetry_events
                    (account_id, install_id, kind, app_version, platform,
                     schema_version, payload, occurred_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        return len(rows)

    def record_feedback(
        self,
        *,
        message: str,
        client: ClientInfo,
        rating: int | None = None,
        category: str | None = None,
        contact: str | None = None,
        account_id: int | None = None,
    ) -> int:
        text = (message or "").strip()
        if not text:
            raise ValidationFailed("Write something to send.", code="empty_message")
        if len(text) > MAX_MESSAGE_CHARS:
            raise ValidationFailed(
                f"Keep it under {MAX_MESSAGE_CHARS} characters.", code="message_too_long"
            )
        if rating is not None and not 1 <= int(rating) <= 5:
            raise ValidationFailed("A rating runs from 1 to 5.", code="bad_rating")
        if category is not None and category not in CATEGORIES:
            raise ValidationFailed(
                f"Category must be one of: {', '.join(sorted(CATEGORIES))}.",
                code="bad_category",
            )
        install = _clean_install_id(client.install_id)
        cursor = self.store.execute(
            """
            INSERT INTO feedback_messages
                (account_id, install_id, rating, category, message, contact,
                 app_version, platform)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id,
                install,
                None if rating is None else int(rating),
                category,
                text,
                (contact or "").strip()[:254] or None,
                (client.app_version or "unknown")[:32],
                (client.platform or "unknown")[:32],
            ),
        )
        return int(cursor.lastrowid)

    # --------------------------------------------------------------- digest

    def digest(self, *, days: int = 7, limit: int = 25) -> dict[str, Any]:
        """What has come in lately, in a shape worth reading over breakfast."""
        window = f"-{max(1, int(days))} days"
        since = ("datetime('now', ?)", (window,))

        def rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
            return [dict(r) for r in self.store.all(sql, params)]

        installs = int(
            self.store.scalar(
                "SELECT COUNT(DISTINCT install_id) FROM telemetry_events "
                "WHERE received_at >= datetime('now', ?)",
                (window,),
            )
            or 0
        )
        events = int(
            self.store.scalar(
                "SELECT COUNT(*) FROM telemetry_events WHERE received_at >= datetime('now', ?)",
                (window,),
            )
            or 0
        )
        return {
            "window_days": days,
            "installs_seen": installs,
            "events": events,
            "by_kind": rows(
                "SELECT kind, COUNT(*) AS n FROM telemetry_events "
                "WHERE received_at >= datetime('now', ?) "
                "GROUP BY kind ORDER BY n DESC",
                (window,),
            ),
            "by_version": rows(
                "SELECT app_version, platform, COUNT(DISTINCT install_id) AS installs "
                "FROM telemetry_events WHERE received_at >= datetime('now', ?) "
                "GROUP BY app_version, platform ORDER BY installs DESC",
                (window,),
            ),
            "errors": rows(
                """
                SELECT json_extract(payload, '$.error_type') AS error_type,
                       json_extract(payload, '$.where')      AS where_,
                       kind,
                       COUNT(*)                              AS n,
                       MAX(received_at)                      AS last_seen
                FROM telemetry_events
                WHERE kind IN ('error', 'crash') AND received_at >= datetime('now', ?)
                GROUP BY error_type, where_, kind
                ORDER BY n DESC
                LIMIT ?
                """,
                (window, limit),
            ),
            "slowest": rows(
                """
                SELECT json_extract(payload, '$.operation')          AS operation,
                       COUNT(*)                                      AS n,
                       CAST(AVG(json_extract(payload, '$.duration_ms')) AS INTEGER) AS mean_ms,
                       MAX(json_extract(payload, '$.duration_ms'))    AS worst_ms
                FROM telemetry_events
                WHERE kind = 'slow_operation' AND received_at >= datetime('now', ?)
                GROUP BY operation ORDER BY mean_ms DESC LIMIT ?
                """,
                (window, limit),
            ),
            "feedback": rows(
                """
                SELECT id, received_at, rating, category, message, contact,
                       app_version, platform, handled_at
                FROM feedback_messages
                WHERE received_at >= datetime('now', ?)
                ORDER BY received_at DESC LIMIT ?
                """,
                (window, limit),
            ),
            "feedback_waiting": int(
                self.store.scalar(
                    "SELECT COUNT(*) FROM feedback_messages WHERE handled_at IS NULL"
                )
                or 0
            ),
        }

    def mark_handled(self, feedback_id: int) -> bool:
        cursor = self.store.execute(
            "UPDATE feedback_messages SET handled_at = datetime('now') "
            "WHERE id = ? AND handled_at IS NULL",
            (feedback_id,),
        )
        return cursor.rowcount > 0

    def forget_install(self, install_id: str) -> int:
        """Erase everything an install ever reported.

        The desktop application offers this, so a student who turns reporting
        off can also take back what was already sent.
        """
        with self.store.transaction() as connection:
            removed = connection.execute(
                "DELETE FROM telemetry_events WHERE install_id = ?", (install_id,)
            ).rowcount
            removed += connection.execute(
                "DELETE FROM feedback_messages WHERE install_id = ?", (install_id,)
            ).rowcount
        return removed
