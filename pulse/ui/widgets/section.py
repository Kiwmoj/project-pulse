"""Section and page headers."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from pulse.ui.navigation import PageSpec
from pulse.ui.widgets.labels import caption, secondary, section_label, styled_label, title
from pulse.ui.widgets.flow_row import FlowRow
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
        # Side by side while there is room, and the hint drops to its own
        # line when there is not. Laid out in a plain row the pair sets a
        # minimum width for the whole page - the label and the hint are
        # short, but together they are wider than a small window.
        row = FlowRow(horizontal_spacing=10, vertical_spacing=2, parent=self)
        layout = hbox(self, spacing=0)
        layout.addWidget(row, 1)

        row.add_widget(section_label(text, parent=row))
        if hint:
            row.add_widget(caption(hint, parent=row))
        sync_height_for_width(self)


def _same_words(left: str | None, right: str | None) -> bool:
    """Whether two labels would read as the same line to a person."""
    if not left or not right:
        return False
    return left.strip().casefold() == right.strip().casefold()


class PageHeader(QWidget):
    """The title block at the top of a page body.

    The window's own header already names the page and describes it. A line
    here that repeats what is up there is printed twice on one screen, a few
    centimetres apart, which is how a page comes to look like a template
    rather than a page - so ``shell`` is given the page's spec and any line
    that repeats it is left out. What is left is what this page has to say
    for itself: a greeting, a summary of the day, the button to start with.
    """

    def __init__(
        self,
        heading_text: str,
        *,
        description: str | None = None,
        eyebrow: str | None = None,
        shell: PageSpec | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._shell = shell
        layout = vbox(self, spacing=6)

        self._eyebrow = section_label(eyebrow or "", parent=self)
        layout.addWidget(self._eyebrow)

        self._title = title(heading_text, parent=self)
        layout.addWidget(self._title)

        self._description = secondary(description or "", parent=self, wrap=True)
        layout.addWidget(self._description)

        self._actions = hbox(spacing=8)
        layout.addLayout(self._actions)
        self._sync_visibility()
        sync_height_for_width(self)

    def _sync_visibility(self) -> None:
        """Show only the lines that are not already on screen above."""
        shell_title = self._shell.title if self._shell else None
        shell_subtitle = self._shell.subtitle if self._shell else None
        heading = self._title.text()
        eyebrow = self._eyebrow.text()

        self._eyebrow.setVisible(
            bool(eyebrow)
            and not _same_words(eyebrow, heading)
            and not _same_words(eyebrow, shell_title)
        )
        self._title.setVisible(
            bool(heading) and not _same_words(heading, shell_title)
        )
        description = self._description.text()
        self._description.setVisible(
            bool(description) and not _same_words(description, shell_subtitle)
        )

        # With every line dropped and no button under them, the block has
        # nothing left to draw: it is hidden rather than left as a band of
        # empty space between the window's header and the page's content.
        has_lines = (
            self._eyebrow.isVisible()
            or self._title.isVisible()
            or self._description.isVisible()
        )
        self.setVisible(has_lines or self._actions.count() > 0)

    def set_title(self, text: str) -> None:
        self._title.setText(text)
        self._sync_visibility()

    def set_description(self, text: str) -> None:
        self._description.setText(text)
        self._sync_visibility()

    def add_action(self, widget: QWidget) -> None:
        """Append a control under the description (left-aligned)."""
        self.setVisible(True)
        if self._actions.count() == 0:
            self._actions.addWidget(widget)
            self._actions.addStretch(1)
        else:
            self._actions.insertWidget(self._actions.count() - 1, widget)


__all__ = ["SectionHeader", "PageHeader", "styled_label"]
