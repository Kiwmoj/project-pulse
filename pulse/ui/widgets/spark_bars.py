"""A small bar per day, for a short run of whole numbers.

The two pyqtgraph charts in Pulse answer questions about minutes over weeks and
months, with axes and tick labels to match. This answers a smaller question -
"what have the last couple of weeks looked like" - and is sized for the corner
of a card, so it paints its own bars rather than carrying a plot around.

A day with nothing recorded still draws its track. An empty fortnight is then
fourteen flat marks, which reads as "nothing yet" rather than as a widget that
failed to draw.
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from pulse.core.datetime_utils import format_short_date
from pulse.ui.theme.theme_manager import ThemeManager

_GAP = 4
_MIN_BAR = 3
_TRACK = 2


class SparkBars(QWidget):
    """Draws one bar per value, oldest on the left."""

    def __init__(
        self,
        theme: ThemeManager,
        *,
        height: int = 64,
        unit: str = "XP",
        accent_role: str = "accent_fill",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._unit = unit
        self._accent_role = accent_role
        self._values: tuple[tuple[date, int], ...] = ()
        self._hovered = -1

        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        theme.theme_changed.connect(self.update)

    # ------------------------------------------------------------- contents

    @property
    def values(self) -> tuple[tuple[date, int], ...]:
        return self._values

    def set_values(self, values: Sequence[tuple[date, int]]) -> None:
        self._values = tuple(values)
        self._hovered = -1
        self.update()

    @property
    def peak(self) -> int:
        return max((points for _day, points in self._values), default=0)

    # -------------------------------------------------------------- hovering

    def _bar_at(self, x: int) -> int:
        if not self._values:
            return -1
        width = self.width() / len(self._values)
        index = int(x // width) if width > 0 else -1
        return index if 0 <= index < len(self._values) else -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        index = self._bar_at(int(event.position().x()))
        if index != self._hovered:
            self._hovered = index
            self.update()
        if index >= 0:
            day, points = self._values[index]
            measured = f"{points} {self._unit}" if points else f"no {self._unit}"
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{format_short_date(day)}: {measured}",
                self,
            )
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        del event
        if self._hovered != -1:
            self._hovered = -1
            self.update()

    # -------------------------------------------------------------- painting

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        del event
        if not self._values:
            return
        colors = self._theme.colors
        accent = QColor(self._theme.color_for_role(self._accent_role))
        quiet = QColor(accent)
        quiet.setAlpha(165)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        slot = self.width() / len(self._values)
        bar_width = max(_MIN_BAR, slot - _GAP)
        peak = self.peak
        usable = max(1.0, self.height() - _TRACK)

        for index, (_day, points) in enumerate(self._values):
            left = index * slot + (slot - bar_width) / 2
            if points <= 0 or peak <= 0:
                painter.setBrush(QColor(colors.surface_raised))
                painter.drawRoundedRect(
                    QRectF(left, self.height() - _TRACK, bar_width, _TRACK), 1, 1
                )
                continue
            tall = max(_MIN_BAR, usable * points / peak)
            painter.setBrush(accent if index == self._hovered else quiet)
            painter.drawRoundedRect(
                QRectF(left, self.height() - tall, bar_width, tall), 2, 2
            )
        painter.end()
