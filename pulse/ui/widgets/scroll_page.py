"""Scrollable page container.

Pages put their content in a :class:`ScrollPage` so a small window or a low
screen resolution degrades into scrolling instead of clipping.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from pulse.ui.widgets.layout_helpers import vbox


class ScrollPage(QScrollArea):
    """A vertical scroll area with a themed, margin-aware content widget."""

    def __init__(
        self,
        *,
        margins: tuple[int, int, int, int] | int = 24,
        spacing: int = 20,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PageScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self._content = QWidget(self)
        self._content.setObjectName("PageContent")
        # No layout-level alignment: a layout with one keeps its size hint
        # instead of filling the widget, which clips wrapped text. Pages push
        # their content up with add_stretch() instead.
        self._layout: QVBoxLayout = vbox(self._content, margins=margins, spacing=spacing)
        self.setWidget(self._content)

    @property
    def content(self) -> QWidget:
        return self._content

    @property
    def layout_box(self) -> QVBoxLayout:
        """The layout page content is added to."""
        return self._layout

    def add_widget(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self._layout.addWidget(widget, stretch)
        return widget

    def add_stretch(self, stretch: int = 1) -> None:
        self._layout.addStretch(stretch)
