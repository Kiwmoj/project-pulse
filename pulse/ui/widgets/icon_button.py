"""A compact icon-only button that follows the active theme."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.theme.theme_manager import ThemeManager


class IconButton(QPushButton):
    """An icon button that brightens on hover.

    Qt cannot recolour an icon from a stylesheet, so the button re-renders its
    glyph on hover and whenever the theme changes.
    """

    def __init__(
        self,
        icon_name: str,
        theme: ThemeManager,
        *,
        tooltip: str = "",
        role: str = "muted",
        hover_role: str = "primary",
        size: int = 16,
        danger: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._icon_name = icon_name
        self._role = role
        self._hover_role = "on_accent" if danger else hover_role
        self._size = size
        self.setObjectName("DangerIconButton" if danger else "IconButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setIconSize(QSize(size, size))
        if tooltip:
            self.setToolTip(tooltip)
        self._render(self._role)
        theme.theme_changed.connect(lambda: self._render(self._role))

    def set_icon_name(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._render(self._role)

    def _render(self, role: str) -> None:
        self.setIcon(self._theme.icon(self._icon_name, role, self._size))

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt naming
        self._render(self._hover_role)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt naming
        self._render(self._role)
        super().leaveEvent(event)
