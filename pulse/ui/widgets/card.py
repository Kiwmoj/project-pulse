"""The dashboard card: the main content container of the application."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLayout, QVBoxLayout, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, sync_height_for_width, vbox


class Card(QFrame):
    """A titled surface that holds one section of a page.

    Parameters
    ----------
    title, subtitle:
        Header text. A card with no title renders only its body.
    icon_name:
        Optional glyph shown in an :class:`IconTile` beside the title.
    variant:
        ``default`` (surface), ``flat`` (recessed) or ``accent``.
    """

    def __init__(
        self,
        title: str | None = None,
        subtitle: str | None = None,
        *,
        theme: ThemeManager | None = None,
        icon_name: str | None = None,
        variant: str = "default",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName(
            {"default": "Card", "flat": "CardFlat", "accent": "CardAccent"}.get(variant, "Card")
        )

        padding = theme.metrics.card_padding if theme else 18
        gap = theme.metrics.card_gap if theme else 12

        self._root: QVBoxLayout = vbox(self, margins=padding, spacing=gap)
        self._header: QHBoxLayout | None = None
        self._action_slot: QHBoxLayout | None = None

        if title is not None:
            self._build_header(title, subtitle, icon_name)

        self._body: QVBoxLayout = vbox(spacing=gap)
        self._root.addLayout(self._body)
        sync_height_for_width(self)

    # ---------------------------------------------------------------- header

    def _build_header(self, title: str, subtitle: str | None, icon_name: str | None) -> None:
        header = hbox(spacing=10)

        if icon_name and self._theme is not None:
            header.addWidget(
                IconTile(icon_name, self._theme, parent=self),
                0,
                Qt.AlignmentFlag.AlignTop,
            )

        text_column = vbox(spacing=1)
        # The title wraps. Most are two or three words and never reach the
        # end of the line, but a card can be titled from something the
        # student wrote - a journal heading, a plan name - and one long
        # title must not set a minimum width for the whole page.
        text_column.addWidget(styled_label(title, "CardTitle", parent=self, wrap=True))
        if subtitle:
            text_column.addWidget(caption(subtitle, parent=self, wrap=True))
        header.addLayout(text_column, 1)

        self._action_slot = hbox(spacing=6)
        self._action_slot.setAlignment(Qt.AlignmentFlag.AlignTop)
        header.addLayout(self._action_slot)

        self._header = header
        self._root.addLayout(header)

    def set_action(self, widget: QWidget) -> None:
        """Place a control (usually a link or icon button) in the header."""
        if self._action_slot is None:
            self._body.addWidget(widget)
            return
        self._action_slot.addWidget(widget)

    # ------------------------------------------------------------------ body

    @property
    def body(self) -> QVBoxLayout:
        """The layout page content should be added to."""
        return self._body

    def add_widget(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self._body.addWidget(widget, stretch)
        sync_height_for_width(self)
        return widget

    def add_layout(self, layout: QLayout, stretch: int = 0) -> QLayout:
        self._body.addLayout(layout, stretch)
        sync_height_for_width(self)
        return layout

    def add_stretch(self, stretch: int = 1) -> None:
        self._body.addStretch(stretch)

    def clear_body(self) -> None:
        """Drop the body's contents so the card can be rebuilt from new data."""
        clear_layout(self._body)
        sync_height_for_width(self)
