"""Empty states.

An empty state is how Pulse says "there is nothing here yet" without
fabricating data. It names what will fill the space and, where the user can act
now, offers the action that does it.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import badge, caption, styled_label
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


class EmptyState(QFrame):
    """A dashed panel explaining why a section has no content."""

    def __init__(
        self,
        title: str,
        message: str,
        *,
        theme: ThemeManager | None = None,
        icon_name: str = "inbox",
        phase: str | None = None,
        bullets: tuple[str, ...] = (),
        action_text: str | None = None,
        on_action: Callable[[], None] | None = None,
        #: A second way out of the empty state, for where there are two
        #: honest ones: write your own, or start from what Pulse ships.
        extra_action_text: str | None = None,
        on_extra_action: Callable[[], None] | None = None,
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("EmptyState")
        self._theme = theme
        self._icon_name = icon_name

        padding = (theme.metrics.card_padding if theme else 18) + (0 if compact else 6)
        layout = vbox(self, margins=padding, spacing=10)

        if theme is not None and not compact:
            self._glyph: QLabel | None = QLabel(self)
            self._glyph.setAlignment(Qt.AlignmentFlag.AlignLeft)
            self._refresh_glyph()
            theme.theme_changed.connect(self._refresh_glyph)
            layout.addWidget(self._glyph)
        else:
            self._glyph = None

        heading_row = hbox(spacing=8)
        heading_row.addWidget(styled_label(title, "EmptyStateTitle", parent=self))
        if phase:
            heading_row.addWidget(badge(phase, variant="violet", parent=self))
        heading_row.addStretch(1)
        layout.addLayout(heading_row)

        layout.addWidget(styled_label(message, "EmptyStateBody", parent=self, wrap=True))

        for item in bullets:
            row = hbox(spacing=8)
            marker = caption("-", parent=self)
            marker.setFixedWidth(8)
            row.addWidget(marker, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(caption(item, parent=self, wrap=True), 1)
            layout.addLayout(row)

        if action_text and on_action is not None:
            buttons = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
            button = QPushButton(action_text, self)
            button.setObjectName("GhostButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda: on_action())
            buttons.add_widget(button)
            if extra_action_text and on_extra_action is not None:
                extra = QPushButton(extra_action_text, self)
                extra.setObjectName("GhostButton")
                extra.setCursor(Qt.CursorShape.PointingHandCursor)
                extra.clicked.connect(lambda: on_extra_action())
                buttons.add_widget(extra)
            layout.addWidget(buttons)

        sync_height_for_width(self)

    def _refresh_glyph(self) -> None:
        if self._glyph is None or self._theme is None:
            return
        self._glyph.setPixmap(self._theme.pixmap(self._icon_name, "muted", 26))
