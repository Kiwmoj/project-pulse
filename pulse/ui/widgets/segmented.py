"""A segmented control: a small row of mutually exclusive options."""

from __future__ import annotations

from typing import Iterable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QPushButton, QSizePolicy, QWidget

from pulse.ui.widgets.flow_row import FlowLayout


class SegmentedControl(QFrame):
    """Pick one of a few options, shown as joined buttons.

    Used where a combo box would be heavier than the choice deserves - a
    period selector, or week versus day on the calendar.
    """

    #: The chosen option's value.
    changed = Signal(str)

    def __init__(
        self,
        options: Sequence[tuple[str, str]],
        *,
        current: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Segment")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}

        # The segments wrap onto a second line rather than forcing the page
        # wider than the window: six of them side by side are wider than a
        # small laptop screen, and a segment cannot shrink below its word.
        layout = FlowLayout(self, margin=0, horizontal_spacing=2, vertical_spacing=2)
        for label, value in options:
            button = QPushButton(label, self)
            button.setObjectName("SegmentButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.clicked.connect(lambda _checked=False, key=value: self._choose(key))
            self._group.addButton(button)
            self._buttons[value] = button
            layout.addWidget(button)

        first = current if current in self._buttons else (options[0][1] if options else "")
        if first:
            self._buttons[first].setChecked(True)
        self._current = first

    @property
    def current(self) -> str:
        return self._current

    def set_current(self, value: str, *, notify: bool = False) -> None:
        """Select ``value`` without emitting, unless ``notify`` is set."""
        button = self._buttons.get(value)
        if button is None or value == self._current:
            return
        button.setChecked(True)
        self._current = value
        if notify:
            self.changed.emit(value)

    def values(self) -> Iterable[str]:
        return self._buttons.keys()

    def _choose(self, value: str) -> None:
        if value == self._current:
            return
        self._current = value
        self.changed.emit(value)
