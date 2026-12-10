"""Persistent sidebar navigation."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLabel, QWidget

from pulse.config.constants import APP_DISPLAY_NAME, APP_TAGLINE, APP_VERSION
from pulse.ui.navigation import PRIMARY_PAGES, SETTINGS_PAGE, PageSpec
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, section_label, styled_label
from pulse.ui.widgets.layout_helpers import divider, hbox, vbox
from pulse.ui.widgets.nav_button import NavButton


class Sidebar(QFrame):
    """Brand, primary navigation and the settings entry point.

    Emits :attr:`page_requested` with a page key; it does not switch pages
    itself, so the window stays the only place that owns navigation state.
    """

    page_requested = Signal(str)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._buttons: dict[str, NavButton] = {}

        self.setObjectName("Sidebar")
        self.setFixedWidth(theme.metrics.sidebar_width)

        margin = 14
        layout = vbox(self, margins=(margin, margin, margin, margin), spacing=10)

        layout.addWidget(self._build_brand())
        layout.addSpacing(6)
        layout.addWidget(section_label("Navigate", parent=self))

        for spec in PRIMARY_PAGES:
            layout.addWidget(self._build_button(spec))

        layout.addStretch(1)
        layout.addWidget(divider(parent=self))
        layout.addWidget(self._build_button(SETTINGS_PAGE))
        layout.addWidget(self._build_footer())

        theme.theme_changed.connect(self._refresh_brand)

    # --------------------------------------------------------------- building

    def _build_brand(self) -> QWidget:
        container = QWidget(self)
        layout = hbox(container, spacing=11)

        self._logo = QLabel(container)
        self._logo.setFixedSize(34, 34)
        self._logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._logo)

        text_column = vbox(spacing=0)
        name = styled_label(APP_DISPLAY_NAME, "BrandName", parent=container)
        brand_font = QFont(self._theme.font_family)
        brand_font.setPixelSize(self._theme.metrics.type_scale.heading)
        brand_font.setWeight(QFont.Weight.Bold)
        brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.0)
        name.setFont(brand_font)
        text_column.addWidget(name)
        text_column.addWidget(caption(APP_TAGLINE, parent=container))
        layout.addLayout(text_column, 1)

        self._refresh_brand()
        return container

    def _build_button(self, spec: PageSpec) -> NavButton:
        button = NavButton(spec, self._theme, parent=self)
        button.clicked.connect(lambda _checked=False, key=spec.key: self.page_requested.emit(key))
        self._buttons[spec.key] = button
        return button

    def _build_footer(self) -> QWidget:
        container = QWidget(self)
        container.setObjectName("SidebarFooter")
        layout = vbox(container, margins=(2, 8, 2, 0), spacing=1)
        layout.addWidget(caption(f"Version {APP_VERSION}", parent=container))
        layout.addWidget(caption("All data stored on this device", parent=container))
        return container

    def _refresh_brand(self) -> None:
        self._logo.setPixmap(self._theme.brand_pixmap(30))

    # ------------------------------------------------------------------ state

    def set_active(self, page_key: str) -> None:
        """Check the button for ``page_key`` and uncheck the others."""
        for key, button in self._buttons.items():
            button.setChecked(key == page_key)

    def button_for(self, page_key: str) -> NavButton | None:
        return self._buttons.get(page_key)
