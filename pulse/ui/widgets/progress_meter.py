"""A thin, theme-painted progress meter."""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from pulse.ui.theme.theme_manager import ThemeManager


class ProgressMeter(QWidget):
    """Shows a 0-1 fraction as a rounded bar.

    Used for genuine ratios only (for example unlocked achievements out of the
    total). A fraction of zero still paints the track, which reads as "none
    yet" rather than as a missing widget.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        fraction: float = 0.0,
        thickness: int = 6,
        # A bar is a fill, so it takes the fill colour rather than the ink
        # an icon or a word would be drawn in.
        accent_role: str = "accent_fill",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._fraction = _clamp(fraction)
        self._thickness = thickness
        self._accent_role = accent_role
        self._animation: QPropertyAnimation | None = None
        self.setFixedHeight(thickness)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.theme_changed.connect(self.update)

    @property
    def fraction(self) -> float:
        return self._fraction

    def set_fraction(self, fraction: float) -> None:
        new_value = _clamp(fraction)
        if new_value != self._fraction:
            self._fraction = new_value
            self.update()

    def animate_to(self, fraction: float, *, duration: int = 700) -> None:
        """Run the bar up to a new fraction instead of jumping to it.

        Used where the change is the news - a level just reached - and not for
        ordinary redraws, where an animation would only delay the number the
        student came to read.
        """
        target = _clamp(fraction)
        if target == self._fraction:
            return
        animation = QPropertyAnimation(self, b"meterFraction", self)
        animation.setDuration(max(0, duration))
        animation.setStartValue(self._fraction)
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation = animation
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    #: Exposed as a Qt property so :meth:`animate_to` can drive it.
    meterFraction = Property(float, fraction.fget, set_fraction)  # type: ignore[arg-type]

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        del event
        colors = self._theme.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        radius = self._thickness / 2
        track = QRectF(0, 0, self.width(), self._thickness)
        # A groove the fill sits in. On white card stock the raised colour
        # is the card itself, which leaves the bar floating on nothing.
        painter.setBrush(QColor(colors.chart_track))
        painter.drawRoundedRect(track, radius, radius)

        if self._fraction > 0:
            filled = QRectF(track)
            filled.setWidth(max(self._thickness, track.width() * self._fraction))
            painter.setBrush(QColor(self._theme.color_for_role(self._accent_role)))
            painter.drawRoundedRect(filled, radius, radius)
        painter.end()


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, float(value)))
