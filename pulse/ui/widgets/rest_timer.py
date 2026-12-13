"""A rest timer for the gap between sets.

It counts down and says so. It does not nag: when the rest is up it says the
rest is up and stops, rather than starting the next set, sounding an alarm or
suggesting the student get on with it. How long to rest, and whether to rest
longer, is theirs to decide.

The countdown is driven by a :class:`QTimer`, but :meth:`tick` is public so a
test can run the clock forward without waiting for real seconds to pass.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QSpinBox, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox

#: What a set of rest defaults to when nothing prescribes one.
DEFAULT_REST_SECONDS: int = 90
_MAX_REST_SECONDS: int = 600


def format_clock(seconds: int) -> str:
    """``1:30`` - the form a stopwatch shows."""
    seconds = max(0, seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


class RestTimer(QFrame):
    """Count down a rest, with the length in the student's hands."""

    #: The countdown reached zero.
    finished = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        *,
        seconds: int = DEFAULT_REST_SECONDS,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("RestTimer")
        self._length = max(1, min(seconds, _MAX_REST_SECONDS))
        self._remaining = self._length

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self.tick)

        layout = vbox(self, margins=(14, 12, 14, 12), spacing=8)
        layout.addWidget(caption("REST", parent=self))

        self._readout = styled_label(format_clock(self._remaining), "TimerReadout", parent=self)
        layout.addWidget(self._readout)

        controls = hbox(spacing=8)
        self._length_box = QSpinBox(self)
        self._length_box.setRange(5, _MAX_REST_SECONDS)
        self._length_box.setSingleStep(15)
        self._length_box.setSuffix(" s")
        self._length_box.setValue(self._length)
        self._length_box.valueChanged.connect(self.set_seconds)
        self._length_box.setToolTip("How long this rest should be")
        controls.addWidget(self._length_box)

        self._start = QPushButton("Start", self)
        self._start.setObjectName("GhostButton")
        self._start.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start.clicked.connect(self.toggle)
        controls.addWidget(self._start)

        self._reset = QPushButton("Reset", self)
        self._reset.setObjectName("LinkButton")
        self._reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset.clicked.connect(self.reset)
        controls.addWidget(self._reset)
        controls.addStretch(1)
        layout.addLayout(controls)

        self._note = caption("", parent=self, wrap=True)
        layout.addWidget(self._note)
        self._sync()

    # -------------------------------------------------------------- state

    @property
    def remaining(self) -> int:
        return self._remaining

    @property
    def running(self) -> bool:
        return self._clock.isActive()

    # ------------------------------------------------------------ controls

    def set_seconds(self, seconds: int) -> None:
        """Set how long a rest is, and start this one over at that length."""
        self._length = max(1, min(int(seconds), _MAX_REST_SECONDS))
        if self._length_box.value() != self._length:
            self._length_box.setValue(self._length)
        self.reset()

    def toggle(self) -> None:
        self.pause() if self.running else self.start()

    def start(self) -> None:
        if self._remaining <= 0:
            self._remaining = self._length
        self._clock.start()
        self._sync()

    def pause(self) -> None:
        self._clock.stop()
        self._sync()

    def reset(self) -> None:
        self._clock.stop()
        self._remaining = self._length
        self._sync()

    def tick(self) -> None:
        """Advance one second. Public so a test need not wait for one."""
        if self._remaining <= 0:
            return
        self._remaining -= 1
        if self._remaining <= 0:
            self._remaining = 0
            self._clock.stop()
            self._sync()
            self.finished.emit()
            return
        self._sync()

    # ------------------------------------------------------------- drawing

    def _sync(self) -> None:
        self._readout.setText(format_clock(self._remaining))
        self._start.setText("Pause" if self.running else "Start")
        if self._remaining <= 0:
            self._note.setText("Rest is up. Start the next set when you are ready.")
        elif self.running:
            self._note.setText("")
        else:
            self._note.setText("")
        self._readout.setProperty("state", "done" if self._remaining <= 0 else "")
        style = self._readout.style()
        style.unpolish(self._readout)
        style.polish(self._readout)


__all__ = ["DEFAULT_REST_SECONDS", "RestTimer", "format_clock"]
