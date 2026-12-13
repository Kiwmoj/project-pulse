"""The Study Mode clock: a focus stretch, then an optional break.

The widget owns the clock and nothing else - it holds no database handle and
writes nothing. It counts, it says what it is counting, and it emits what
happened so the page can record it. :meth:`tick` is public so a test can run
an hour forward without waiting for one.

It does not nag. When the focus is up it says so and moves to the break, or
stops; it never starts another stretch on its own, and it never tells the
student to keep going.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QLineEdit, QPushButton, QSpinBox, QWidget

from pulse.services.study_service import (
    BREAK_CHOICES,
    DEFAULT_BREAK_MINUTES,
    DEFAULT_FOCUS_MINUTES,
    DURATION_CHOICES,
    MAX_FOCUS_MINUTES,
    MIN_FOCUS_MINUTES,
)
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.segmented import SegmentedControl

#: Phases the clock can be in.
IDLE: Final[str] = "idle"
FOCUS: Final[str] = "focus"
BREAK: Final[str] = "break"

#: How often the seconds are handed to the page to be written down.
PERSIST_EVERY: Final[int] = 15


def format_clock(seconds: int) -> str:
    """``24:05`` - minutes and seconds, as a clock shows them."""
    seconds = max(0, seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


class FocusTimer(QFrame):
    """Count a focus session down, and hand up what it counted."""

    #: Start was pressed: (planned minutes, subject).
    started = Signal(int, str)
    #: Time to write the clock down: (focus seconds, break seconds).
    progressed = Signal(int, int)
    #: The session ran to the end of what was planned.
    completed = Signal(int, int)
    #: The student ended it early.
    stopped = Signal(int, int)
    #: The phase changed, so the page can redraw around it.
    phase_changed = Signal(str)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("FocusTimer")

        self._phase = IDLE
        self._focus_seconds = 0
        self._break_seconds = 0
        self._since_write = 0
        self._planned = DEFAULT_FOCUS_MINUTES
        self._break = DEFAULT_BREAK_MINUTES

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self.tick)

        padding = theme.metrics.card_padding
        column = vbox(self, margins=(padding, padding, padding, padding), spacing=12)

        self._phase_label = caption("READY", parent=self)
        column.addWidget(self._phase_label)
        self._readout = styled_label(
            format_clock(self._planned * 60), "TimerReadout", parent=self
        )
        column.addWidget(self._readout)

        self._length = SegmentedControl(
            tuple((label, str(minutes)) for label, minutes in DURATION_CHOICES),
            current=str(DEFAULT_FOCUS_MINUTES),
            parent=self,
        )
        self._length.changed.connect(self._on_length)
        lengths = hbox(spacing=10)
        lengths.addWidget(self._length)
        self._custom = QSpinBox(self)
        self._custom.setRange(MIN_FOCUS_MINUTES, MAX_FOCUS_MINUTES)
        self._custom.setSingleStep(5)
        self._custom.setSuffix(" min")
        self._custom.setValue(DEFAULT_FOCUS_MINUTES)
        self._custom.setToolTip("Any length you like, up to two hours")
        self._custom.valueChanged.connect(self._on_custom)
        lengths.addWidget(self._custom)
        lengths.addStretch(1)
        column.addLayout(lengths)

        self._break_control = SegmentedControl(
            tuple((label, str(minutes)) for label, minutes in BREAK_CHOICES),
            current=str(DEFAULT_BREAK_MINUTES),
            parent=self,
        )
        self._break_control.changed.connect(self._on_break)
        breaks = hbox(spacing=10)
        breaks.addWidget(caption("Break after", parent=self))
        breaks.addWidget(self._break_control)
        breaks.addStretch(1)
        column.addLayout(breaks)

        self._subject = QLineEdit(self)
        self._subject.setMaxLength(60)
        self._subject.setPlaceholderText("Subject (optional) - Physics, French, coursework")
        column.addWidget(self._subject)

        self._notes = QLineEdit(self)
        self._notes.setMaxLength(200)
        self._notes.setPlaceholderText("What you worked on (optional, saved when it ends)")
        column.addWidget(self._notes)

        controls = hbox(spacing=8)
        self._primary = QPushButton("Start focus", self)
        self._primary.setObjectName("PrimaryButton")
        self._primary.setCursor(Qt.CursorShape.PointingHandCursor)
        self._primary.clicked.connect(self._on_primary)
        controls.addWidget(self._primary)

        self._end = QPushButton("End session", self)
        self._end.setObjectName("GhostButton")
        self._end.setCursor(Qt.CursorShape.PointingHandCursor)
        self._end.clicked.connect(self.stop_session)
        self._end.setVisible(False)
        controls.addWidget(self._end)
        controls.addStretch(1)
        column.addLayout(controls)

        self._note = caption("", parent=self, wrap=True)
        column.addWidget(self._note)
        self._sync()

    # ----------------------------------------------------------------- state

    @property
    def phase(self) -> str:
        return self._phase

    @property
    def running(self) -> bool:
        return self._clock.isActive()

    @property
    def is_active(self) -> bool:
        """True while a session is open, whether or not the clock is ticking."""
        return self._phase != IDLE

    @property
    def focus_seconds(self) -> int:
        return self._focus_seconds

    @property
    def break_seconds(self) -> int:
        return self._break_seconds

    @property
    def planned_minutes(self) -> int:
        return self._planned

    @property
    def break_minutes(self) -> int:
        return self._break

    @property
    def subject(self) -> str:
        return self._subject.text().strip()

    @property
    def notes(self) -> str:
        return self._notes.text().strip()

    @property
    def remaining(self) -> int:
        """Seconds left in the stretch being counted."""
        if self._phase == BREAK:
            return max(0, self._break * 60 - self._break_seconds)
        if self._phase == FOCUS:
            return max(0, self._planned * 60 - self._focus_seconds)
        return self._planned * 60

    # -------------------------------------------------------------- settings

    def _on_length(self, value: str) -> None:
        self._set_planned(int(value))

    def _on_custom(self, value: int) -> None:
        self._set_planned(int(value))

    def _set_planned(self, minutes: int) -> None:
        if self.is_active:  # pragma: no cover - the controls are disabled
            return
        self._planned = max(MIN_FOCUS_MINUTES, min(MAX_FOCUS_MINUTES, minutes))
        if self._custom.value() != self._planned:
            self._custom.blockSignals(True)
            self._custom.setValue(self._planned)
            self._custom.blockSignals(False)
        self._sync()

    def _on_break(self, value: str) -> None:
        self._break = int(value)
        self._sync()

    # -------------------------------------------------------------- controls

    def _on_primary(self) -> None:
        if not self.is_active:
            self.start_session()
        elif self.running:
            self.pause()
        else:
            self.resume()

    def start_session(self) -> None:
        """Begin a focus stretch and tell the page to open a record."""
        if self.is_active:  # pragma: no cover - the button says Pause by then
            return
        self._focus_seconds = 0
        self._break_seconds = 0
        self._since_write = 0
        self._phase = FOCUS
        self._clock.start()
        self._lock_controls(True)
        self.started.emit(self._planned, self.subject)
        self.phase_changed.emit(self._phase)
        self._sync()

    def set_subject(self, subject: str) -> None:
        """Put a subject in the box, unless a session is already running."""
        if self.is_active:
            return
        self._subject.setText(subject)

    def pause(self) -> None:
        """Stop counting. Paused time is not focus and is not counted as any."""
        if not self.running:
            return
        self._clock.stop()
        self.progressed.emit(self._focus_seconds, self._break_seconds)
        self._sync()

    def resume(self) -> None:
        if self.is_active and not self.running:
            self._clock.start()
            self._sync()

    def stop_session(self) -> None:
        """End it early. What it ran is kept; nothing is rounded up."""
        if not self.is_active:
            return
        self._clock.stop()
        focus, breaks = self._focus_seconds, self._break_seconds
        self._reset_state()
        # The note is still readable while the signal is handled, and cleared
        # afterwards: the page saves it with the session it belongs to.
        self.stopped.emit(focus, breaks)
        self._notes.clear()
        self.phase_changed.emit(self._phase)
        self._sync()

    def _complete(self) -> None:
        self._clock.stop()
        focus, breaks = self._focus_seconds, self._break_seconds
        self._reset_state()
        self.completed.emit(focus, breaks)
        self._notes.clear()
        self.phase_changed.emit(self._phase)
        self._sync()
        self._note.setText(
            "Session recorded. Start another when you want one - there is no "
            "streak to keep up."
        )

    def _reset_state(self) -> None:
        self._phase = IDLE
        self._focus_seconds = 0
        self._break_seconds = 0
        self._since_write = 0
        self._lock_controls(False)

    def _lock_controls(self, locked: bool) -> None:
        self._length.setEnabled(not locked)
        self._custom.setEnabled(not locked)
        self._break_control.setEnabled(not locked)
        self._subject.setReadOnly(locked)
        self._end.setVisible(locked)

    # ------------------------------------------------------------ the clock

    def tick(self) -> None:
        """Advance one second. Public so a test need not wait for one.

        A tick while the clock is paused is not a second of focus, and is not
        counted as one: the QTimer is stopped, and so is this.
        """
        if not self.running:
            return
        if self._phase == FOCUS:
            self._focus_seconds += 1
            if self._focus_seconds >= self._planned * 60:
                if self._break > 0:
                    self._phase = BREAK
                    self.progressed.emit(self._focus_seconds, self._break_seconds)
                    self.phase_changed.emit(self._phase)
                    self._sync()
                    return
                self._complete()
                return
        elif self._phase == BREAK:
            self._break_seconds += 1
            if self._break_seconds >= self._break * 60:
                self._complete()
                return
        else:  # pragma: no cover - the clock is stopped when idle
            return

        self._since_write += 1
        if self._since_write >= PERSIST_EVERY:
            self._since_write = 0
            self.progressed.emit(self._focus_seconds, self._break_seconds)
        self._sync()

    # ------------------------------------------------------------- drawing

    def _sync(self) -> None:
        self._readout.setText(format_clock(self.remaining))
        if self._phase == FOCUS:
            self._phase_label.setText("FOCUS" if self.running else "PAUSED")
        elif self._phase == BREAK:
            self._phase_label.setText("BREAK" if self.running else "BREAK, PAUSED")
        else:
            self._phase_label.setText("READY")

        if not self.is_active:
            self._primary.setText("Start focus")
        elif self.running:
            self._primary.setText("Pause")
        else:
            self._primary.setText("Resume")

        if self._phase == BREAK:
            self._note.setText(
                "Focus is up. Stand up, look out of a window, get some water."
            )
        elif self._phase == FOCUS and not self.running:
            self._note.setText("Paused. The clock is not counting this.")
        elif self._phase == FOCUS:
            self._note.setText("")


__all__ = ["BREAK", "FOCUS", "IDLE", "PERSIST_EVERY", "FocusTimer", "format_clock"]
