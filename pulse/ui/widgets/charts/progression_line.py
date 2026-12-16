"""How one movement has gone: the heaviest set of each day it was logged.

A line rather than bars, because the points are a sequence of sessions rather
than a set of periods, and the gaps between them are uneven.

Only days the movement was actually logged become points. The line joining
them is a reading aid, not a claim about the days in between: nothing was
recorded then, and nothing is interpolated.
"""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QToolTip, QWidget

from pulse.core.datetime_utils import format_short_date
from pulse.services.strength_service import Progression
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.charts.axis import nice_axis

pg.setConfigOptions(antialias=True)

_MARKER_SIZE = 9
_HOVER_SIZE = 13
#: How close, in index units, the pointer has to be to count as "on" a point.
_HIT_RADIUS = 0.4


class ProgressionChart(pg.PlotWidget):
    """The heaviest set logged on each day, oldest on the left."""

    #: A point was clicked. Carries its :class:`ProgressionPoint`.
    point_selected = Signal(object)

    def __init__(
        self,
        theme: ThemeManager,
        *,
        height: int = 180,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent)
        self._theme = theme
        self._progression: Progression | None = None
        self._hovered = -1
        self._line: pg.PlotDataItem | None = None

        self.setMinimumHeight(height)
        self.setBackground(None)
        self.setMouseTracking(True)

        plot = self.getPlotItem()
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setMouseEnabled(x=False, y=False)
        plot.setDefaultPadding(0.0)
        plot.getAxis("left").setWidth(46)
        plot.getAxis("bottom").setHeight(26)
        for edge in ("top", "right"):
            plot.showAxis(edge, False)

        self.scene().sigMouseMoved.connect(self._on_mouse_moved)
        self.scene().sigMouseClicked.connect(self._on_mouse_clicked)
        theme.theme_changed.connect(self._restyle)
        self._restyle()

    # ------------------------------------------------------------------ data

    def set_progression(self, progression: Progression) -> None:
        """Draw ``progression``. Safe to call repeatedly; the plot is rebuilt."""
        self._progression = progression
        self._hovered = -1
        self._redraw()

    # --------------------------------------------------------------- drawing

    def _weights(self) -> list[float]:
        progression = self._progression
        if progression is None:
            return []
        return [
            point.heaviest_kg
            for point in progression.points
            if point.heaviest_kg is not None
        ]

    def _redraw(self) -> None:
        plot = self.getPlotItem()
        plot.clear()
        self._line = None
        progression = self._progression
        if progression is None or not progression.has_weights:
            return

        colors = self._theme.colors
        points = [
            (index, point)
            for index, point in enumerate(progression.points)
            if point.heaviest_kg is not None
        ]
        xs = [index for index, _point in points]
        ys = [point.heaviest_kg for _index, point in points]

        self._line = plot.plot(
            xs,
            ys,
            # A line has to be read, not just noticed, so it is drawn in
            # the ink; the accent marks the points it was measured at.
            pen=pg.mkPen(QColor(colors.accent_ink), width=2),
            symbol="o",
            symbolSize=_MARKER_SIZE,
            symbolBrush=pg.mkBrush(QColor(colors.accent)),
            symbolPen=pg.mkPen(None),
        )
        self._line.setZValue(10)

        plot.getAxis("bottom").setTicks([self._day_ticks(progression)])
        peak = max(ys)
        floor = min(ys)
        span = max(peak - floor, 1.0)
        ticks, bottom, top = nice_axis(peak, bottom=max(0.0, floor - span * 0.25))
        plot.setYRange(bottom, top, padding=0)
        plot.setXRange(-0.4, max(len(progression.points) - 0.6, 0.6), padding=0)
        plot.getAxis("left").setTicks([ticks])

    @staticmethod
    def _day_ticks(progression: Progression) -> list[tuple[float, str]]:
        """Label the ends and the middle, so a long run of days stays readable."""
        points = progression.points
        if not points:
            return []
        wanted = sorted({0, len(points) // 2, len(points) - 1})
        return [(float(index), format_short_date(points[index].day)) for index in wanted]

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

    def _point_at(self, scene_position: QPointF) -> int:
        progression = self._progression
        if progression is None or self._line is None:
            return -1
        if not self.getPlotItem().sceneBoundingRect().contains(scene_position):
            return -1
        where = self.getPlotItem().vb.mapSceneToView(scene_position)
        index = round(where.x())
        if not 0 <= index < len(progression.points):
            return -1
        if abs(where.x() - index) > _HIT_RADIUS:
            return -1
        if progression.points[index].heaviest_kg is None:
            return -1
        return int(index)

    def _on_mouse_moved(self, scene_position: QPointF) -> None:
        index = self._point_at(scene_position)
        if index == self._hovered:
            return
        self._hovered = index
        if self._line is not None:
            sizes = [
                _HOVER_SIZE if position == index else _MARKER_SIZE
                for position, point in enumerate(self._progression.points if self._progression else ())
                if point.heaviest_kg is not None
            ]
            self._line.setSymbolSize(sizes)

        if index < 0 or self._progression is None:
            QToolTip.hideText()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        QToolTip.showText(
            self.cursor().pos(), self._progression.points[index].tooltip, self
        )

    def _on_mouse_clicked(self, event: object) -> None:
        if self._progression is None or self._hovered < 0:
            return
        self.point_selected.emit(self._progression.points[self._hovered])

    def leaveEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        self._hovered = -1
        if self._line is not None:
            self._line.setSymbolSize(_MARKER_SIZE)
        QToolTip.hideText()
        super().leaveEvent(event)


def progression_caption(progression: Progression) -> str:
    """One sentence saying what the chart above it shows."""
    if progression.is_empty:
        return "No sets logged for this exercise yet."
    days = len(progression.points)
    sessions = f"{days} {'day' if days == 1 else 'days'}"
    total = f"{progression.total_sets} {'set' if progression.total_sets == 1 else 'sets'}"
    if not progression.has_weights:
        return (
            f"{total} across {sessions}. No weights were recorded, so there is "
            "nothing to plot."
        )
    peak = progression.peak_weight_kg
    return f"{total} across {sessions}. Heaviest set so far {peak:g} kg."


__all__ = ["ProgressionChart", "progression_caption"]
