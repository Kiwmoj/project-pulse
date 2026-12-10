"""A single figure with its label - the smallest dashboard component."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, metric_label, metric_value
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


class StatTile(QFrame):
    """Displays one measured value.

    The caller supplies an already-formatted value: a tile never computes or
    invents a figure, and a value of ``"-"`` is the honest way to show that
    nothing has been recorded yet.
    """

    def __init__(
        self,
        label: str,
        value: str,
        *,
        unit: str | None = None,
        hint: str | None = None,
        theme: ThemeManager | None = None,
        icon_name: str | None = None,
        icon_role: str = "accent",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatTile")

        padding = theme.metrics.card_padding - 4 if theme else 14
        layout = vbox(self, margins=padding, spacing=6)

        top = hbox(spacing=8)
        top.addWidget(metric_label(label, parent=self), 1)
        if icon_name and theme is not None:
            from pulse.ui.widgets.icon_tile import IconTile  # local: avoids a cycle

            top.addWidget(
                IconTile(icon_name, theme, role=icon_role, size=theme.metrics.icon_size - 2)
            )
        layout.addLayout(top)

        value_row = hbox(spacing=5)
        self._value_label = metric_value(value, parent=self)
        value_row.addWidget(self._value_label, 0, Qt.AlignmentFlag.AlignBottom)
        if unit:
            value_row.addWidget(caption(unit, parent=self), 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        layout.addLayout(value_row)

        if hint:
            layout.addWidget(caption(hint, parent=self, wrap=True))

        sync_height_for_width(self)

    def set_value(self, value: str) -> None:
        self._value_label.setText(value)
