"""A compact list row: icon, title, metadata and a trailing value."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import badge, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox


class InfoRow(QFrame):
    """One line of a list - a scheduled lesson, a logged activity, a fact.

    Every value is supplied by the caller from stored data; the row only lays
    it out.
    """

    def __init__(
        self,
        title: str,
        *,
        meta: str | None = None,
        trailing: str | None = None,
        trailing_badge: str | None = None,
        badge_variant: str = "default",
        icon_name: str | None = None,
        icon_role: str = "secondary",
        theme: ThemeManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ListRow")

        padding = 11 if theme is None else max(9, theme.metrics.card_padding - 8)
        layout = hbox(self, margins=(padding, padding - 2, padding, padding - 2), spacing=11)

        if icon_name and theme is not None:
            layout.addWidget(
                IconTile(
                    icon_name,
                    theme,
                    role=icon_role,
                    size=theme.metrics.icon_size - 2,
                    parent=self,
                )
            )

        text_column = vbox(spacing=2)
        # The title wraps for the same reason the meta line does: most are a
        # few words, but a row can be titled from something the student wrote
        # - a journal heading, an entry title - and one long title must not
        # set a minimum width for the whole page.
        text_column.addWidget(styled_label(title, "RowTitle", parent=self, wrap=True))
        if meta:
            # The meta line wraps. A row that holds a sentence would otherwise
            # set a minimum width for the whole page, and push everything else
            # out of a narrow window to keep one line unbroken.
            text_column.addWidget(styled_label(meta, "RowMeta", parent=self, wrap=True))
        layout.addLayout(text_column, 1)

        if trailing:
            layout.addWidget(
                styled_label(
                    trailing,
                    "RowTitle",
                    parent=self,
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
            )
        if trailing_badge:
            layout.addWidget(badge(trailing_badge, variant=badge_variant, parent=self))
