"""Usage reports, and the rules this application holds itself to.

The point of this module is that PULSE learns when it breaks. The constraint
is that its users are mostly minors, so what it may learn is narrow and what it
must tell them is not optional. Four rules, enforced here rather than promised
in a document:

1. **Nothing is collected before the student has been told.** Until the notice
   has been shown and acknowledged, :meth:`record` drops everything. There is
   no window in which reporting is on by default because the dialog has not
   appeared yet.
2. **Nothing is collected when it is switched off.** Turning it off also
   empties whatever is still queued, so a report cannot leave after the
   decision to stop sending them.
3. **An install is a random id, not a person.** It is generated here, stored
   with the preferences, and can be replaced - after which nothing already
   sent can be connected to anything sent later.
4. **The payloads carry no writing.** What a student types is never an
   argument to :meth:`record`. The server's whitelist is the second line of
   that defence; this is the first.

"Automatic" means the student does not press send. It does not mean secret.
"""

from __future__ import annotations

import json
import platform
import secrets
from dataclasses import dataclass
from typing import Any, Final

from pulse.config.constants import APP_VERSION
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.remote import RemoteError
from pulse.services.settings_service import SettingsService

logger = get_logger(__name__)

#: Bumped when the notice itself changes materially, so students are shown the
#: new wording rather than being counted as having agreed to it already.
NOTICE_VERSION: Final[int] = 1

#: Event kinds this application sends, and the fields each may carry. The
#: server keeps its own copy of this and drops anything not on it; having it
#: here too means a mistake is caught before it leaves the computer.
ALLOWED: Final[dict[str, frozenset[str]]] = {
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

MAX_QUEUE = 500
SEND_BATCH = 100


@dataclass(frozen=True, slots=True)
class ReportingState:
    notice_seen: bool
    enabled: bool
    install_id: str
    queued: int

    @property
    def collecting(self) -> bool:
        return self.notice_seen and self.enabled


class TelemetryService:
    """Queues reports locally and sends them when there is somewhere to send."""

    def __init__(self, data: DataContext, settings: SettingsService) -> None:
        self._data = data
        self._settings = settings

    @property
    def _db(self):
        return self._data.db

    # ------------------------------------------------------------- consent

    def notice_seen(self) -> bool:
        return self._settings.reporting_notice_version() >= NOTICE_VERSION

    def enabled(self) -> bool:
        return self._settings.reporting_enabled()

    def collecting(self) -> bool:
        return self.notice_seen() and self.enabled()

    def record_notice_shown(self, *, enabled: bool) -> None:
        """Remember that the student has read the notice and what they chose."""
        self._settings.set_reporting_notice_version(NOTICE_VERSION)
        self.set_enabled(enabled)

    def set_enabled(self, enabled: bool) -> None:
        self._settings.set_reporting_enabled(enabled)
        if not enabled:
            # Nothing may leave after the decision to stop sending.
            self.clear_queue()
        logger.info("Usage reporting %s", "on" if enabled else "off")

    # ---------------------------------------------------------- install id

    def install_id(self) -> str:
        existing = self._settings.install_id()
        if existing:
            return existing
        fresh = secrets.token_hex(8)
        self._settings.set_install_id(fresh)
        return fresh

    def reset_install_id(self) -> str:
        """Start again as an unrelated install."""
        fresh = secrets.token_hex(8)
        self._settings.set_install_id(fresh)
        self.clear_queue()
        logger.info("Reporting install id replaced")
        return fresh

    def client_info(self) -> dict[str, Any]:
        return {
            "install_id": self.install_id(),
            "app_version": APP_VERSION,
            "platform": platform.system().lower()[:32] or "unknown",
            # Which schema this copy is on. It is the single most useful
            # number when a report arrives from a version that is behind.
            "schema_version": self._schema_version(),
        }

    def _schema_version(self) -> int | None:
        return self._db.schema_version

    # -------------------------------------------------------------- queue

    def record(self, kind: str, **fields: Any) -> bool:
        """Queue one report. Returns False when nothing was recorded."""
        if not self.collecting():
            return False
        allowed = ALLOWED.get(kind)
        if allowed is None:
            logger.debug("Not a reportable event: %s", kind)
            return False

        payload = {
            key: value
            for key, value in fields.items()
            if key in allowed and isinstance(value, (bool, int, float, str))
        }
        dropped = sorted(set(fields) - set(payload))
        if dropped:
            logger.debug("Dropped fields not declared for %s: %s", kind, dropped)

        with self._db.transaction():
            self._db.execute(
                "INSERT INTO telemetry_queue (kind, payload) VALUES (?, ?)",
                (kind, json.dumps(payload, separators=(",", ":"), sort_keys=True)),
            )
            # Keep the queue bounded. An application that cannot reach the
            # server for a month must not grow its database without limit.
            self._db.execute(
                """
                DELETE FROM telemetry_queue WHERE id IN (
                    SELECT id FROM telemetry_queue ORDER BY id DESC LIMIT -1 OFFSET ?
                )
                """,
                (MAX_QUEUE,),
            )
        return True

    def queued(self) -> int:
        return int(self._db.query_one("SELECT COUNT(*) AS n FROM telemetry_queue")["n"])

    def clear_queue(self) -> int:
        with self._db.transaction():
            cursor = self._db.execute("DELETE FROM telemetry_queue")
        return cursor.rowcount

    # -------------------------------------------------------------- send

    def send_queued(self, client, token: str | None = None) -> int:
        """Send what is queued. Anything that fails stays queued."""
        if not self.collecting():
            return 0
        rows = self._db.query_all(
            "SELECT id, kind, payload, occurred_at FROM telemetry_queue "
            "ORDER BY id LIMIT ?",
            (SEND_BATCH,),
        )
        if not rows:
            return 0

        events = [
            {
                "kind": row["kind"],
                "payload": json.loads(row["payload"]),
                "occurred_at": row["occurred_at"],
            }
            for row in rows
        ]
        try:
            client.send_events(events, client=self.client_info(), token=token)
        except RemoteError as error:
            with self._db.transaction():
                self._db.execute(
                    "UPDATE telemetry_queue SET attempts = attempts + 1 WHERE id IN "
                    f"({','.join('?' for _ in rows)})",
                    tuple(row["id"] for row in rows),
                )
            logger.info("Usage reports stay queued: %s", error.message)
            return 0

        with self._db.transaction():
            self._db.execute(
                f"DELETE FROM telemetry_queue WHERE id IN "
                f"({','.join('?' for _ in rows)})",
                tuple(row["id"] for row in rows),
            )
        return len(rows)

    def send_feedback(
        self,
        client,
        *,
        message: str,
        rating: int | None = None,
        category: str | None = None,
        contact: str | None = None,
        token: str | None = None,
    ) -> dict[str, Any]:
        """Send what a student wrote.

        Not gated on the reporting switch: they typed this, read it and pressed
        send. Turning off automatic reports is not a request to be unable to
        report a bug.
        """
        return client.send_feedback(
            client=self.client_info(),
            message=message,
            rating=rating,
            category=category,
            contact=contact,
            token=token,
        )

    def forget_everything_sent(self, client) -> dict[str, Any]:
        """Ask the server to erase everything this install ever reported."""
        answer = client.forget_install(self.install_id())
        self.clear_queue()
        return answer

    # ------------------------------------------------------------- state

    def state(self) -> ReportingState:
        return ReportingState(
            notice_seen=self.notice_seen(),
            enabled=self.enabled(),
            install_id=self.install_id(),
            queued=self.queued(),
        )
