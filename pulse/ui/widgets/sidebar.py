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


#: Width of the rail once the labels are dropped: an icon and its padding.
COMPACT_WIDTH: int = 62


class Sidebar(QFrame):
    """Brand, primary navigation and the settings entry point.

    Emits :attr:`page_requested` with a page key; it does not switch pages
    itself, so the window stays the only place that owns navigation state.

    On a narrow window it collapses to a rail of icons rather than being
    hidden: a student on a small laptop needs the navigation more than they
    need the word beside each icon, and a navigation bar that disappears
    leaves nothing to navigate with.
    """

    page_requested = Signal(str)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._buttons: dict[str, NavButton] = {}

        self.setObjectName("Sidebar")
        self._compact = False
        self.setFixedWidth(theme.metrics.sidebar_width)

        margin = 14
        self._layout = vbox(self, margins=(margin, margin, margin, margin), spacing=10)
        layout = self._layout

        self._brand = self._build_brand()
        layout.addWidget(self._brand)
        layout.addSpacing(6)
        self._navigate_label = section_label("Navigate", parent=self)
        layout.addWidget(self._navigate_label)

        for spec in PRIMARY_PAGES:
            layout.addWidget(self._build_button(spec))

        layout.addStretch(1)
        self._divider = divider(parent=self)
        layout.addWidget(self._divider)
        layout.addWidget(self._build_button(SETTINGS_PAGE))
        self._footer = self._build_footer()
        layout.addWidget(self._footer)

        theme.theme_changed.connect(self._refresh_brand)

    # --------------------------------------------------------------- building

    def _build_brand(self) -> QWidget:
        container = QWidget(self)
        layout = hbox(container, spacing=11)

        self._logo = QLabel(container)
        self._logo.setFixedSize(34, 34)
        self._logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._logo)

        self._brand_text = QWidget(container)
        text_column = vbox(self._brand_text, spacing=0)
        name = styled_label(APP_DISPLAY_NAME, "BrandName", parent=container)
        brand_font = QFont(self._theme.font_family)
        brand_font.setPixelSize(self._theme.metrics.type_scale.heading)
        brand_font.setWeight(QFont.Weight.Bold)
        brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.0)
        name.setFont(brand_font)
        text_column.addWidget(name)
        text_column.addWidget(caption(APP_TAGLINE, parent=container))
        layout.addWidget(self._brand_text, 1)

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
        # Not a fixed string any more. It said "All data stored on this
        # device", which stopped being true the moment accounts arrived, and a
        # footer that quietly lies about where a student's records are is
        # worse than no footer.
        self._storage_note = caption("All data stored on this device", parent=container)
        layout.addWidget(self._storage_note)
        return container

    def _refresh_brand(self) -> None:
        self._logo.setPixmap(self._theme.brand_pixmap(30))

    # ------------------------------------------------------------- narrowing

    @property
    def is_compact(self) -> bool:
        return self._compact

    def set_storage_note(self, *, signed_in: bool, email: str | None = None) -> None:
        """Say where the records are, truthfully.

        Signed in, a copy is on a server, and the footer has to admit it.
        """
        if signed_in:
            self._storage_note.setText(
                f"Stored here, copied to your account{f' ({email})' if email else ''}"
            )
        else:
            self._storage_note.setText("All data stored on this device")

    def set_compact(self, compact: bool) -> None:
        """Drop to a rail of icons, or come back to the full sidebar."""
        if compact == self._compact:
            return
        self._compact = compact

        margin = 8 if compact else 14
        self._layout.setContentsMargins(margin, 14, margin, 14)
        self.setFixedWidth(
            COMPACT_WIDTH if compact else self._theme.metrics.sidebar_width
        )
        self._brand_text.setVisible(not compact)
        self._navigate_label.setVisible(not compact)
        self._footer.setVisible(not compact)
        for button in self._buttons.values():
            button.set_compact(compact)

    # ------------------------------------------------------------------ state

    def set_active(self, page_key: str) -> None:
        """Check the button for ``page_key`` and uncheck the others."""
        for key, button in self._buttons.items():
            button.setChecked(key == page_key)

    def button_for(self, page_key: str) -> NavButton | None:
        return self._buttons.get(page_key)
