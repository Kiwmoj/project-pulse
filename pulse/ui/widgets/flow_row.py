"""A row of controls that wraps onto the next line instead of overflowing.

A toolbar holding a label, five filter chips and a link is wider than a
1024-pixel window can give it. Qt's box layouts cannot help: a chip has a
fixed width, so the row either forces the page wider than the window or has
its last controls cut off the right-hand edge.

This lays the controls out left to right and starts a new line when the next
one would not fit, and reports the height that takes for the width it was
given, so the page reserves room for every line rather than for the first.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QWidget

from pulse.ui.widgets.layout_helpers import sync_height_for_width


class FlowLayout(QLayout):
    """Left-to-right layout that wraps, and knows its height for a width."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        margin: int = 0,
        horizontal_spacing: int = 7,
        vertical_spacing: int = 7,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = horizontal_spacing
        self._v_spacing = vertical_spacing
        # Qt asks for the height at a given width over and over while a page
        # lays out - tens of thousands of times on a long page - and working
        # it out means walking every item. The answers are kept per width
        # until something changes, which Qt announces through invalidate().
        # A handful of widths come up in practice, so the map stays tiny.
        self._measured: dict[int, int] = {}
        self.setContentsMargins(margin, margin, margin, margin)

    # ------------------------------------------------------- QLayout plumbing

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt naming
        self._items.append(item)
        self._measured.clear()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt naming
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt naming
        if 0 <= index < len(self._items):
            self._measured.clear()
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 - Qt naming
        """Nothing stretches: a wrapped row is as tall as its lines need."""
        return Qt.Orientation(0)

    # ------------------------------------------------------------------ sizing

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt naming
        return True

    def invalidate(self) -> None:  # noqa: N802 - Qt naming
        """Qt says something changed, so the measurements no longer hold."""
        self._measured.clear()
        super().invalidate()

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt naming
        known = self._measured.get(width)
        if known is not None:
            return known
        height = self._arrange(QRect(0, 0, width, 0), apply=False)
        self._measured[width] = height
        return height

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt naming
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        """The width one line would take, which is what the row prefers.

        Reporting the minimum here instead would be read by an enclosing
        horizontal layout as the width this row wants, and it would be handed
        one control's worth of space and wrap even where the whole row fits.
        """
        width = 0
        height = 0
        for index, item in enumerate(self._items):
            hint = item.sizeHint()
            width += hint.width() + (self._h_spacing if index else 0)
            height = max(height, hint.height())
        return QSize(width, height) + self._margin_size()

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt naming
        """One control wide: that is the narrowest the row can usefully be."""
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size + self._margin_size()

    def _margin_size(self) -> QSize:
        margins = self.contentsMargins()
        return QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )

    # ------------------------------------------------------------- the layout

    def _arrange(self, rect: QRect, *, apply: bool) -> int:
        """Place (or just measure) the items, returning the height needed."""
        left, top, right, bottom = self.getContentsMargins()
        area = rect.adjusted(left, top, -right, -bottom)

        x = area.x()
        y = area.y()
        line_height = 0

        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line_height > 0:
                x = area.x()
                y += line_height + self._v_spacing
                line_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._h_spacing
            line_height = max(line_height, hint.height())

        return y + line_height - rect.y() + bottom


class FlowRow(QWidget):
    """A widget holding a :class:`FlowLayout`, ready to drop into a column."""

    def __init__(
        self,
        *,
        horizontal_spacing: int = 7,
        vertical_spacing: int = 7,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._flow = FlowLayout(
            self,
            horizontal_spacing=horizontal_spacing,
            vertical_spacing=vertical_spacing,
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        sync_height_for_width(self)

    def add_widget(self, widget: QWidget) -> QWidget:
        """Append a control to the end of the row."""
        widget.setParent(self)
        self._flow.addWidget(widget)
        self._resync()
        return widget

    def add_widgets(self, widgets: Iterable[QWidget]) -> None:
        """Append several controls, measuring the row once at the end."""
        for widget in widgets:
            widget.setParent(self)
            self._flow.addWidget(widget)
        self._resync()

    def yield_width_to_neighbours(self) -> None:
        """Treat the single-line width as a ceiling rather than a claim.

        In a row beside a column of text, the default policy makes this hold
        on to the width one line would take and squeezes the text instead.
        """
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)

    def _resync(self) -> None:
        sync_height_for_width(self)
        self.setMinimumHeight(self._flow.heightForWidth(max(1, self.width())))
        self.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802, ANN001 - Qt naming
        """Re-reserve the height the new width needs.

        ``heightForWidth`` alone is not enough: a layout above this one may
        not forward it, and a minimum height is honoured everywhere.
        """
        super().resizeEvent(event)
        needed = self._flow.heightForWidth(event.size().width())
        if needed > 0 and needed != self.minimumHeight():
            self.setMinimumHeight(needed)


__all__ = ["FlowLayout", "FlowRow"]
