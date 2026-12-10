"""Section and page headers."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from pulse.ui.widgets.labels import caption, secondary, section_label, styled_label, title
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


class SectionHeader(QWidget):
    """A small label that opens a group of cards inside a page."""

    def __init__(
        self,
        text: str,
        *,
        hint: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = hbox(self, spacing=10)
        layout.addWidget(section_label(text, parent=self))
        if hint:
            layout.addWidget(caption(hint, parent=self))
        layout.addStretch(1)


class PageHeader(QWidget):
    """The title block at the top of a page body."""

    def __init__(
        self,
        heading_text: str,
        *,
        description: str | None = None,
        eyebrow: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = vbox(self, spacing=6)

        if eyebrow:
            layout.addWidget(section_label(eyebrow, parent=self))

        self._title = title(heading_text, parent=self)
        layout.addWidget(self._title)

        self._description = None
        if description:
            self._description = secondary(description, parent=self, wrap=True)
            layout.addWidget(self._description)

        self._actions = hbox(spacing=8)
        layout.addLayout(self._actions)
        sync_height_for_width(self)

    def set_title(self, text: str) -> None:
        self._title.setText(text)

    def set_description(self, text: str) -> None:
        if self._description is not None:
            self._description.setText(text)

    def add_action(self, widget: QWidget) -> None:
        """Append a control under the description (left-aligned)."""
        if self._actions.count() == 0:
            self._actions.addWidget(widget)
            self._actions.addStretch(1)
        else:
            self._actions.insertWidget(self._actions.count() - 1, widget)


__all__ = ["SectionHeader", "PageHeader", "styled_label"]
