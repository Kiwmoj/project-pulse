"""Running something slow without freezing the window.

Every call to the account server blocks: a sign-in waits on a password hash
the server deliberately made expensive, and a first sync can move hundreds of
records. Done on the interface thread, the window stops repainting and Windows
offers to close it for you.

The rule this module exists to keep: **nothing here touches a widget.** A job
runs a plain function with no Qt in it and hands the result back through a
signal, which Qt delivers on the interface thread. Services are already written
Qt-free, which is what makes that possible.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from pulse.core.logging_setup import get_logger

logger = get_logger(__name__)


class _JobSignals(QObject):
    done = Signal(object)
    failed = Signal(object)


class _Job(QRunnable):
    def __init__(self, work: Callable[[], Any]) -> None:
        super().__init__()
        self._work = work
        self.signals = _JobSignals()
        # QThreadPool deletes a runnable as soon as it returns. That took the
        # Python object carrying these signals with it, and a signal queued to
        # the interface thread was dropped before Qt could deliver it: the job
        # ran, and the callback never happened. The worker keeps a reference
        # until the callback has run, and the pool is told not to interfere.
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result = self._work()
        except Exception as error:  # noqa: BLE001 - reported, never swallowed
            logger.debug("Background job failed: %s", error, exc_info=True)
            self._report(self.signals.failed, error)
        else:
            self._report(self.signals.done, result)

    @staticmethod
    def _report(signal: Signal, value: Any) -> None:
        """Emit, unless whoever asked has gone.

        A dialog closed while a sign-in was in flight takes its worker, and so
        the signal object, with it. Emitting from a deleted QObject raises
        rather than being dropped, on a pool thread where nothing would catch
        it, so it is caught here. There is nobody left to report to.
        """
        try:
            signal.emit(value)
        except RuntimeError:
            logger.debug("Nothing left to report a finished job to")


class Worker(QObject):
    """Runs jobs for one widget, and stops caring when that widget goes.

    A dialog that is closed while a sign-in is in flight must not have its
    callbacks run afterwards: the widgets they would touch are gone. The worker
    is a child of the widget, so Qt destroys it alongside, and the job notices
    there is nobody to report to.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        self._running = 0
        self._in_flight: set[_Job] = set()

    @property
    def busy(self) -> bool:
        return self._running > 0

    def run(
        self,
        work: Callable[[], Any],
        *,
        on_done: Callable[[Any], None],
        on_failed: Callable[[Exception], None],
    ) -> None:
        """Run ``work`` off the interface thread and report back on it."""
        job = _Job(work)
        self._running += 1
        self._in_flight.add(job)

        def finished(value: Any) -> None:
            self._settle(job)
            on_done(value)

        def broke(error: Exception) -> None:
            self._settle(job)
            on_failed(error)

        job.signals.done.connect(finished)
        job.signals.failed.connect(broke)
        self._pool.start(job)

    def _settle(self, job: "_Job") -> None:
        self._running = max(0, self._running - 1)
        self._in_flight.discard(job)

    def wait(self, milliseconds: int = 5000) -> bool:
        """Block until the queued jobs finish. For tests and for shutdown."""
        return self._pool.waitForDone(milliseconds)
