"""Icon container: a rounded tile holding one themed glyph."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.layout_helpers import vbox


class IconTile(QFrame):
    """A square tile with a centred icon, used to label cards and rows.

    The tile keeps a reference to the theme manager so it can re-render its
    icon in the new colour when the user switches theme.
    """

    def __init__(
        self,
        icon_name: str,
        theme: ThemeManager,
        *,
        accent: bool = False,
        role: str | None = None,
        size: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._icon_name = icon_name
        self._role = role or ("accent" if accent else "secondary")
        self._size = size
        self.setObjectName("IconTileAccent" if accent else "IconTile")

        layout = vbox(self, margins=0, spacing=0)
        self._glyph = QLabel(self)
        self._glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._glyph)

        self.refresh()
        theme.theme_changed.connect(self.refresh)

    def refresh(self) -> None:
        """Re-render the glyph for the active theme."""
        self._glyph.setPixmap(self._theme.pixmap(self._icon_name, self._role, self._size))

    def set_icon(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self.refresh()
