"""One self-reported rating: a question, five steps, and the word for each.

The control always offers "Not said", because a check-in with three answers
is a check-in and a student should never have to invent a number to get past
a form.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.services.recovery_service import Scale
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.segmented import SegmentedControl

_NOT_SAID: Final[str] = ""


class RatingPicker(QFrame):
    """A one-to-five rating with the words that go with each step."""

    #: The rating changed; ``-1`` means it was cleared.
    changed = Signal(int)

    def __init__(
        self,
        scale: Scale,
        theme: ThemeManager,
        *,
        value: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._scale = scale
        self._theme = theme
        self.setObjectName("RatingPicker")

        column = vbox(self, margins=(0, 0, 0, 0), spacing=6)
        column.addWidget(styled_label(scale.label, "RowTitle", parent=self))
        column.addWidget(caption(scale.question, parent=self, wrap=True))

        options = ((("Not said"), _NOT_SAID),) + tuple(
            (str(step), str(step)) for step in range(1, 6)
        )
        self._control = SegmentedControl(
            options, current=str(value) if value else _NOT_SAID, parent=self
        )
        self._control.changed.connect(self._on_changed)
        row = hbox(spacing=10)
        row.addWidget(self._control)
        self._word = caption(scale.word_for(value), parent=self)
        row.addWidget(self._word)
        row.addStretch(1)
        column.addLayout(row)

    # ------------------------------------------------------------------ api

    @property
    def scale(self) -> Scale:
        return self._scale

    @property
    def value(self) -> int | None:
        picked = self._control.current
        return int(picked) if picked else None

    def set_value(self, value: int | None) -> None:
        self._control.set_current(str(value) if value else _NOT_SAID)
        self._word.setText(self._scale.word_for(value))

    def _on_changed(self, picked: str) -> None:
        value = int(picked) if picked else None
        self._word.setText(self._scale.word_for(value))
        self.changed.emit(value if value is not None else -1)


__all__ = ["RatingPicker"]
