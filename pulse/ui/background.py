"""Syncing and sending reports without anybody pressing a button.

Everything this drives already existed and was tested, and none of it ran. The
usage reports queued locally and were never sent; syncing happened only when a
student opened Settings and pressed "Sync now". A feature that works when
called and is never called is the same, from where the student stands, as a
feature that does not work.

Three rules it keeps:

* **Nothing happens until a server has been set up.** Not "the default
  address", not localhost - until this computer has actually been pointed at a
  PULSE server, this does nothing at all, opens no socket, and a fresh install
  stays silent. ``tests/test_no_network_until_asked.py`` holds that line.
* **It never blocks the window.** The work runs on the worker thread and
  reports back through a signal.
* **It never interrupts.** A failed sync writes a line the Settings page can
  show and is otherwise invisible. Students get no dialog because the network
  was slow.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from pulse.core.logging_setup import get_logger
from pulse.services.account_service import SyncReport
from pulse.services.remote import RemoteClient, RemoteError
from pulse.ui.work import Worker

logger = get_logger(__name__)

#: Long enough after start-up that it never competes with drawing the first
#: page, short enough that a student who signs in on a second computer sees
#: their records arrive while they are still looking at it.
FIRST_RUN_MS = 8_000

#: Between runs. Syncing a few records is cheap; doing it every minute over a
#: school network is not, and nothing here is time-critical.
INTERVAL_MS = 15 * 60_000


@dataclass(frozen=True, slots=True)
class Outcome:
    """What one background pass did."""

    report: SyncReport | None = None
    reports_sent: int = 0
    error: str = ""

    @property
    def did_anything(self) -> bool:
        return bool(self.report and self.report.total) or self.reports_sent > 0


class BackgroundWork(QObject):
    """Runs a sync and a report flush on a timer."""

    finished = Signal(object)

    def __init__(self, services, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._services = services
        self._worker = Worker(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)
        self._running = False
        self._stopped = False

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._stopped = False
        self._timer.start(FIRST_RUN_MS)

    def stop(self) -> None:
        """Stop scheduling. A pass already in flight finishes on its own."""
        self._stopped = True
        self._timer.stop()

    @property
    def busy(self) -> bool:
        return self._running

    # ----------------------------------------------------------------- work

    def request_now(self) -> bool:
        """Run a pass immediately. False means one is already running."""
        if self._running:
            return False
        self._tick()
        return True

    def _tick(self) -> None:
        if self._running or self._stopped:
            return
        if not self._anything_to_do():
            self._reschedule()
            return
        self._running = True
        self._worker.run(self._pass, on_done=self._done, on_failed=self._broke)

    def _anything_to_do(self) -> bool:
        """Whether this computer has been set up to talk to anything at all."""
        services = self._services
        if services.sync.account() is None:
            # No server has ever been entered. There is nowhere to sync to and
            # nowhere to send a report, so PULSE opens no connection.
            return False
        return services.accounts.signed_in() or services.telemetry.collecting()

    def _pass(self) -> Outcome:
        """The actual work. Runs off the interface thread; touches no widget."""
        services = self._services
        report: SyncReport | None = None
        sent = 0
        trouble = ""

        if services.accounts.signed_in():
            try:
                report = services.accounts.sync_now()
            except RemoteError as error:
                trouble = error.message

        # Reports go to the account's server, so with no account there is
        # nowhere to send them and they stay queued. Without the address
        # check they would be posted at whatever is listening on the old
        # loopback default - which on a student's own machine could be
        # anything at all.
        address = services.accounts.server_url()
        if services.telemetry.collecting() and address:
            token = None
            if services.accounts.signed_in():
                try:
                    token = services.accounts.access_token()
                except RemoteError:
                    # A report is not worth refusing over a stale token; it is
                    # recorded without an account against it.
                    token = None
            try:
                sent = services.telemetry.send_queued(
                    RemoteClient(address), token
                )
            except RemoteError as error:
                trouble = trouble or error.message

        return Outcome(report=report, reports_sent=sent, error=trouble)

    # --------------------------------------------------------------- results

    def _done(self, outcome: Outcome) -> None:
        self._running = False
        if outcome.did_anything:
            logger.info(
                "Background pass: %s, %d report(s) sent",
                outcome.report.describe() if outcome.report else "no sync",
                outcome.reports_sent,
            )
        self.finished.emit(outcome)
        self._reschedule()

    def _broke(self, error: Exception) -> None:
        self._running = False
        # Deliberately quiet. The student did not ask for this to happen now,
        # so they are not told it failed; the Settings page shows the last
        # error when they go looking.
        logger.info("Background pass failed: %s", error)
        self.finished.emit(Outcome(error=str(error)))
        self._reschedule()

    def _reschedule(self) -> None:
        if not self._stopped:
            self._timer.start(INTERVAL_MS)
