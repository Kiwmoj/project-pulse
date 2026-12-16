"""The weekly activity chart.

A PyQtGraph plot rather than hand-drawn bars, because the chart has to be
interactive: hovering a day reports exactly what was recorded on it, and
clicking one opens that day in the activity feed.

Every bar is a measured value. A day with nothing recorded draws a thin track
at zero rather than a short bar, so an empty day cannot be mistaken for a
small one.
"""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QToolTip, QWidget

from pulse.services.dashboard_service import WeeklySummary
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.charts.axis import nice_axis

pg.setConfigOptions(antialias=True)

#: Fraction of the slot each bar fills.
_BAR_WIDTH = 0.56
#: Opacity of a day that is not today.
_PAST_ALPHA = 165
_HOVER_ALPHA = 225
#: Height, in minutes, of the marker drawn for a day with nothing recorded.
_EMPTY_TRACK_FRACTION = 0.015
#: Headroom above the tallest bar so its value label is not clipped.


class WeeklyActivityChart(pg.PlotWidget):
    """Seven bars of recorded minutes, one per day of the week."""

    #: A day was clicked. Carries the :class:`datetime.date`.
    day_selected = Signal(object)

    def __init__(
        self,
        theme: ThemeManager,
        *,
        height: int = 200,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._theme = theme
        self._week: WeeklySummary | None = None
        self._hovered = -1
        self._bars: pg.BarGraphItem | None = None

        self.setMinimumHeight(height)
        self.setBackground(None)
        self.setMouseTracking(True)

        plot = self.getPlotItem()
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setMouseEnabled(x=False, y=False)
        plot.setDefaultPadding(0.0)
        plot.showAxis("left", True)
        plot.showAxis("bottom", True)
        plot.getAxis("left").setWidth(42)
        plot.getAxis("bottom").setHeight(26)
        for edge in ("top", "right"):
            plot.showAxis(edge, False)

        self.scene().sigMouseMoved.connect(self._on_mouse_moved)
        self.scene().sigMouseClicked.connect(self._on_mouse_clicked)
        theme.theme_changed.connect(self._restyle)
        self._restyle()

    # ------------------------------------------------------------------ data

    def set_week(self, week: WeeklySummary) -> None:
        """Draw ``week``. Safe to call repeatedly; the plot is rebuilt."""
        self._week = week
        self._hovered = -1
        self._redraw()

    # --------------------------------------------------------------- drawing

    def _redraw(self) -> None:
        plot = self.getPlotItem()
        plot.clear()
        self._bars = None
        week = self._week
        if week is None:
            return

        # A day with nothing recorded still gets a sliver, so the row of days
        # reads as a row rather than as gaps where bars failed to draw.
        empty_track = max(1.0, week.peak_minutes * _EMPTY_TRACK_FRACTION)
        heights = [
            float(bar.minutes) if bar.minutes else empty_track for bar in week.bars
        ]
        self._bars = pg.BarGraphItem(
            x=list(range(len(week.bars))),
            height=heights,
            width=_BAR_WIDTH,
            brushes=self._brushes(),
            pen=pg.mkPen(None),
        )
        self._bars.setZValue(10)  # above the grid lines
        plot.addItem(self._bars)

        plot.getAxis("bottom").setTicks(
            [[(index, bar.label) for index, bar in enumerate(week.bars)]]
        )
        peak = max(week.peak_minutes, 1)
        ticks, bottom, top = nice_axis(peak, whole=True)
        plot.setYRange(bottom, top, padding=0)
        plot.setXRange(-0.6, len(week.bars) - 0.4, padding=0)
        plot.getAxis("left").setTicks([ticks])

    def _brushes(self) -> list[QColor]:
        """One brush per bar: today in full accent, the rest dimmed."""
        colors = self._theme.colors
        brushes: list[QColor] = []
        for index, bar in enumerate(self._week.bars if self._week else ()):
            if not bar.minutes:
                brushes.append(QColor(colors.chart_track))
                continue
            # Today in the accent, the rest of the week quiet behind it.
            color = QColor(colors.accent if bar.is_today else colors.border_strong)
            if index == self._hovered:
                color.setAlpha(_HOVER_ALPHA if not bar.is_today else 255)
            elif not bar.is_today:
                color.setAlpha(_PAST_ALPHA)
            brushes.append(color)
        return brushes

    def _restyle(self) -> None:
        """Re-colour axes and grid for the active theme."""
        colors = self._theme.colors
        scale = self._theme.metrics.type_scale
        plot = self.getPlotItem()
        plot.showGrid(x=False, y=True, alpha=0.22)
        # The grid belongs behind the data. Left where Qt puts it, a line
        # is drawn across the bars and reads as a seam in them.
        for grid_edge in ("left", "bottom"):
            plot.getAxis(grid_edge).setZValue(-1000)

        for edge in ("left", "bottom"):
            axis = plot.getAxis(edge)
            axis.setPen(pg.mkPen(colors.chart_grid, width=1))
            axis.setTextPen(pg.mkPen(colors.text_muted))
            font = self._theme.base_font()
            font.setPixelSize(scale.micro)
            axis.setStyle(tickFont=font, tickLength=0, tickTextOffset=6)
        self._redraw()

    # ----------------------------------------------------------- interaction

    def _bar_at(self, scene_position: QPointF) -> int:
        """Index of the bar under a scene position, or ``-1``."""
        week = self._week
        if week is None or self._bars is None:
            return -1
        view = self.getPlotItem().vb
        if not self.getPlotItem().sceneBoundingRect().contains(scene_position):
            return -1
        point = view.mapSceneToView(scene_position)
        index = round(point.x())
        if 0 <= index < len(week.bars) and abs(point.x() - index) <= _BAR_WIDTH:
            return int(index)
        return -1

    def _on_mouse_moved(self, scene_position: QPointF) -> None:
        index = self._bar_at(scene_position)
        if index == self._hovered:
            return
        self._hovered = index
        if self._bars is not None:
            self._bars.setOpts(brushes=self._brushes())

        if index < 0 or self._week is None:
            QToolTip.hideText()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return

        bar = self._week.bars[index]
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if bar.minutes else Qt.CursorShape.ArrowCursor
        )
        QToolTip.showText(self.cursor().pos(), bar.tooltip, self)

    def _on_mouse_clicked(self, event: object) -> None:
        """Clicking a day with activity opens it in the feed."""
        week = self._week
        if week is None or self._hovered < 0:
            return
        bar = week.bars[self._hovered]
        if not bar.minutes:
            return
        self.day_selected.emit(bar.day)

    def leaveEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        self._hovered = -1
        if self._bars is not None:
            self._bars.setOpts(brushes=self._brushes())
        QToolTip.hideText()
        super().leaveEvent(event)


def week_has_data(week: WeeklySummary | None) -> bool:
    """True when at least one day in ``week`` has recorded minutes."""
    return bool(week and not week.is_empty)


__all__ = ["WeeklyActivityChart", "week_has_data"]
