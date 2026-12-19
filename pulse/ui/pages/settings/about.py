"""Build and runtime facts, and what PULSE does with the network."""

from __future__ import annotations

import sys

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt, qVersion
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from pulse.config.constants import APP_PHASE, APP_VERSION
from pulse.ui.dialogs.shortcuts import ShortcutsDialog
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.labels import caption, styled_label

#: This used to say PULSE "makes no network requests", which was true when it
#: was written and stopped being true the day accounts were added. An About
#: box that is out of date about the one thing a student might check it for
#: is worse than no About box.
#:
#: It names no other card. An earlier version said "described below" when the
#: reporting card is above this one, and that card is not built at all when
#: PULSE runs without telemetry.
NETWORK = (
    "Every record you make is written to the local database shown above, and "
    "stays there. PULSE reaches the network only for the things you switch on "
    "yourself: signing in to a PULSE server and syncing to it, and the usage "
    "reports you can turn on in Settings. With no account and reporting off, "
    "it makes no network requests at all."
)


class AboutCard(Card):
    """Versions, and an honest sentence about what leaves the machine."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(
            "About Pulse",
            "Build and runtime information",
            theme=theme,
            icon_name="info",
            parent=parent,
        )
        self.theme = theme

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)

        facts = (
            ("Version", APP_VERSION),
            ("Development stage", APP_PHASE),
            ("Python", sys.version.split()[0]),
            ("PySide6", pyside_version),
            ("Qt", qVersion()),
        )
        for row, (key, value) in enumerate(facts):
            grid.addWidget(styled_label(key, "InfoKey", parent=self), row, 0)
            grid.addWidget(styled_label(value, "InfoValue", parent=self), row, 1)
        self.add_layout(grid)

        self.add_widget(caption(NETWORK, parent=self, wrap=True))

        shortcuts = QPushButton("Keyboard shortcuts", self)
        shortcuts.setObjectName("GhostButton")
        shortcuts.setCursor(Qt.CursorShape.PointingHandCursor)
        shortcuts.setToolTip("Also opens with F1, from anywhere in PULSE.")
        shortcuts.clicked.connect(self._show_shortcuts)
        self.add_widget(shortcuts)

    def _show_shortcuts(self) -> None:
        ShortcutsDialog(self.theme, parent=self).exec()
