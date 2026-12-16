"""A bar per period: how much was done each week, or each month.

The weekly chart on the Command Center answers "what did I do on each day of
this week". This one answers "how has this gone over time", so its bars are
periods rather than days and its range is given to it rather than fixed at
seven.

A period with nothing recorded draws a thin track at zero, the same way the
daily chart does, so an empty week reads as empty rather than as a bar that
failed to draw. Nothing is interpolated between periods.
"""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QToolTip, QWidget

from pulse.core.datetime_utils import format_duration
from pulse.services.treadmill_service import TrendSeries
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.charts.axis import nice_axis

pg.setConfigOptions(antialias=True)

_BAR_WIDTH = 0.6
_PAST_ALPHA = 170
_HOVER_ALPHA = 235
_EMPTY_TRACK_FRACTION = 0.015


class TrendChart(pg.PlotWidget):
    """Recorded minutes per period, oldest on the left."""

    #: A period was clicked. Carries its :class:`TrendPoint`.
    period_selected = Signal(object)

    def __init__(
        self,
        theme: ThemeManager,
        *,
        height: int = 180,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._theme = theme
        self._series: TrendSeries | None = None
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

    def set_series(self, series: TrendSeries) -> None:
        """Draw ``series``. Safe to call repeatedly; the plot is rebuilt."""
        self._series = series
        self._hovered = -1
        self._redraw()

    # --------------------------------------------------------------- drawing

    def _redraw(self) -> None:
        plot = self.getPlotItem()
        plot.clear()
        self._bars = None
        series = self._series
        if series is None:
            return

        peak = max(series.peak_minutes, 1)
        empty_track = max(1.0, peak * _EMPTY_TRACK_FRACTION)
        heights = [
            float(point.minutes) if point.minutes else empty_track
            for point in series.points
        ]
        self._bars = pg.BarGraphItem(
            x=list(range(len(series.points))),
            height=heights,
            width=_BAR_WIDTH,
            brushes=self._brushes(),
            pen=pg.mkPen(None),
        )
        self._bars.setZValue(10)
        plot.addItem(self._bars)

        plot.getAxis("bottom").setTicks(
            [[(index, point.label) for index, point in enumerate(series.points)]]
        )
        ticks, bottom, top = nice_axis(peak, whole=True)
        plot.setYRange(bottom, top, padding=0)
        plot.setXRange(-0.6, len(series.points) - 0.4, padding=0)
        plot.getAxis("left").setTicks([ticks])

    def _brushes(self) -> list[QColor]:
        """The newest period in full accent, the rest dimmed."""
        colors = self._theme.colors
        series = self._series
        points = series.points if series else ()
        newest = len(points) - 1
        brushes: list[QColor] = []
        for index, point in enumerate(points):
            if point.is_empty:
                brushes.append(QColor(colors.chart_track))
                continue
            # The newest period is the one being read; the rest are there
            # for comparison, so they are drawn quiet rather than coloured.
            color = QColor(colors.accent if index == newest else colors.border_strong)
            if index == self._hovered:
                color.setAlpha(_HOVER_ALPHA if index != newest else 255)
            elif index != newest:
                color.setAlpha(_PAST_ALPHA)
            brushes.append(color)
        return brushes

    def _restyle(self) -> None:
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
        series = self._series
        if series is None or self._bars is None:
            return -1
        if not self.getPlotItem().sceneBoundingRect().contains(scene_position):
            return -1
        point = self.getPlotItem().vb.mapSceneToView(scene_position)
        index = round(point.x())
        if 0 <= index < len(series.points) and abs(point.x() - index) <= _BAR_WIDTH:
            return int(index)
        return -1

    def _on_mouse_moved(self, scene_position: QPointF) -> None:
        index = self._bar_at(scene_position)
        if index == self._hovered:
            return
        self._hovered = index
        if self._bars is not None:
            self._bars.setOpts(brushes=self._brushes())

        if index < 0 or self._series is None:
            QToolTip.hideText()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return

        point = self._series.points[index]
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if not point.is_empty
            else Qt.CursorShape.ArrowCursor
        )
        QToolTip.showText(self.cursor().pos(), point.tooltip, self)

    def _on_mouse_clicked(self, event: object) -> None:
        series = self._series
        if series is None or self._hovered < 0:
            return
        point = series.points[self._hovered]
        if point.is_empty:
            return
        self.period_selected.emit(point)

    def leaveEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        self._hovered = -1
        if self._bars is not None:
            self._bars.setOpts(brushes=self._brushes())
        QToolTip.hideText()
        super().leaveEvent(event)


def series_caption(series: TrendSeries) -> str:
    """One sentence saying what the chart above it adds up to."""
    if series.is_empty:
        return "Nothing recorded in this range yet."
    period = "week" if series.grain == "week" else "month"
    active = series.active_periods
    plural = period if active == 1 else f"{period}s"
    sentence = (
        f"{format_duration(series.total_minutes)} across {active} {plural}"
    )
    if series.total_distance_km:
        sentence += f", {series.total_distance_km:g} km in all"
    return sentence + "."


__all__ = ["TrendChart", "series_caption"]
