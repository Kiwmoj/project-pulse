"""Sidebar navigation button."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.navigation import PageSpec
from pulse.ui.theme.theme_manager import ThemeManager


class NavButton(QPushButton):
    """A checkable row in the sidebar that selects one page.

    The button re-renders its icon on theme change, and uses the muted colour
    while unselected so the active page reads clearly.
    """

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec.label, parent)
        self.spec = spec
        self._theme = theme

        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Tab focus only: a click must not leave a ring that reads as
        # the selected state while another page is open.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setIconSize(QSize(theme.metrics.icon_size, theme.metrics.icon_size))
        if spec.subtitle:
            self.setToolTip(spec.subtitle)

        self.refresh_icon()
        theme.theme_changed.connect(self.refresh_icon)
        self.toggled.connect(lambda _checked: self.refresh_icon())

    @property
    def page_key(self) -> str:
        return self.spec.key

    def refresh_icon(self) -> None:
        """Use the accent colour when active, muted otherwise."""
        role = "accent" if self.isChecked() else "muted"
        self.setIcon(self._theme.icon(self.spec.icon, role))
        self.setIconSize(QSize(self._theme.metrics.icon_size, self._theme.metrics.icon_size))
