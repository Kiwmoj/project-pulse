"""A grid that reflows as the window changes size.

Dashboard rows ask for a preferred number of columns and a minimum sensible
item width. When the window is too narrow for that many columns the grid drops
to fewer rather than clipping, which is what keeps the application usable at
its minimum supported size and on low-resolution displays.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QWidget

from pulse.ui.widgets.layout_helpers import sync_height_for_width


class ResponsiveGrid(QWidget):
    """Lays widgets out in as many equal columns as the width allows."""

    def __init__(
        self,
        *,
        columns: int = 4,
        min_item_width: int = 190,
        gap: int = 16,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._preferred_columns = max(1, columns)
        self._min_item_width = max(80, min_item_width)
        self._gap = gap
        self._items: list[QWidget] = []
        self._columns = self._preferred_columns

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(gap)
        self._grid.setVerticalSpacing(gap)

    # -------------------------------------------------------------- contents

    def add_widget(self, widget: QWidget) -> QWidget:
        self._items.append(widget)
        self._apply(self._columns_for(self.width()), force=True)
        return widget

    def set_widgets(self, widgets: Iterable[QWidget]) -> None:
        self._items = list(widgets)
        self._apply(self._columns_for(self.width()), force=True)

    @property
    def columns(self) -> int:
        return self._columns

    # --------------------------------------------------------------- sizing

    def _columns_for(self, width: int) -> int:
        if width <= 0:
            return self._preferred_columns
        fits = (width + self._gap) // (self._min_item_width + self._gap)
        return max(1, min(self._preferred_columns, int(fits)))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        """Report a single column's width so the page can always shrink."""
        hint = super().minimumSizeHint()
        return QSize(self._min_item_width, hint.height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._apply(self._columns_for(event.size().width()))

    def _apply(self, columns: int, *, force: bool = False) -> None:
        if columns == self._columns and not force:
            return
        self._columns = columns
        _detach_all(self._grid)

        for index, widget in enumerate(self._items):
            self._grid.addWidget(widget, index // columns, index % columns)

        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
        self._grid.setColumnMinimumWidth(columns - 1, 0)
        sync_height_for_width(self)


def _detach_all(grid: QGridLayout) -> None:
    """Remove every item from the grid without destroying the widgets."""
    while grid.count():
        item = grid.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)


def build_responsive_grid(
    widgets: Sequence[QWidget],
    *,
    columns: int,
    min_item_width: int,
    gap: int,
    parent: QWidget | None = None,
) -> ResponsiveGrid:
    """Convenience constructor used by the dashboard sections."""
    grid = ResponsiveGrid(
        columns=columns, min_item_width=min_item_width, gap=gap, parent=parent
    )
    for widget in widgets:
        widget.setParent(grid)
    grid.set_widgets(widgets)
    return grid
