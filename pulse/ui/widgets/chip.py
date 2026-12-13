"""Chips: small pills that label a category or toggle a filter.

A category's colour is data rather than style - it comes from the catalogue,
not from a selector - so :class:`CategoryChip` tints itself from the active
theme instead of being listed in the stylesheet once per category.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox

#: How strongly a category's hue tints the chip background.
_TINT_ALPHA = 38
_BORDER_ALPHA = 90


class ColorDot(QFrame):
    """A small filled circle in one of the theme's category hues."""

    def __init__(
        self,
        color_role: str,
        theme: ThemeManager,
        *,
        diameter: int = 8,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._role = color_role
        self._diameter = diameter
        self.setFixedSize(QSize(diameter, diameter))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        theme.theme_changed.connect(self.update)

    def set_role(self, color_role: str) -> None:
        self._role = color_role
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._theme.color_for_role(self._role)))
        painter.drawEllipse(self.rect())
        painter.end()


class CategoryChip(QFrame):
    """A tinted pill naming one activity type or schedule category."""

    def __init__(
        self,
        text: str,
        color_role: str,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._role = color_role
        self.setObjectName("CategoryChip")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        layout = hbox(self, margins=(8, 3, 9, 3), spacing=6)
        self._dot = ColorDot(color_role, theme, parent=self)
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self._label = styled_label(text, "ChipText", parent=self)
        layout.addWidget(self._label)

        self._restyle()
        theme.theme_changed.connect(self._restyle)

    def set_category(self, text: str, color_role: str) -> None:
        self._label.setText(text)
        self._role = color_role
        self._dot.set_role(color_role)
        self._restyle()

    def _restyle(self) -> None:
        """Tint the pill from the category hue at a fixed, readable strength."""
        hue = QColor(self._theme.color_for_role(self._role))
        fill = QColor(hue)
        fill.setAlpha(_TINT_ALPHA)
        line = QColor(hue)
        line.setAlpha(_BORDER_ALPHA)
        radius = self._theme.metrics.radius_sm
        self.setStyleSheet(
            f"#CategoryChip {{ background-color: rgba({fill.red()},{fill.green()},"
            f"{fill.blue()},{fill.alphaF():.3f}); border: 1px solid rgba({line.red()},"
            f"{line.green()},{line.blue()},{line.alphaF():.3f}); "
            f"border-radius: {radius}px; }}"
            f"#ChipText {{ color: {hue.name()}; font-size: "
            f"{self._theme.metrics.type_scale.micro}px; font-weight: 600; }}"
        )


class FilterChip(QPushButton):
    """A checkable chip used to narrow a list."""

    def __init__(
        self,
        text: str,
        *,
        value: str,
        count: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(_chip_label(text, count), parent)
        self.value = value
        self._label = text
        self.setObjectName("FilterChip")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # A click must not leave a focus ring that reads as "selected".
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_count(self, count: int | None) -> None:
        """Show a new tally beside the label, or none at all."""
        self.setText(_chip_label(self._label, count))


def _chip_label(text: str, count: int | None) -> str:
    """``Legs  4`` when there is a tally, and just ``Legs`` when there is not."""
    return text if count is None else f"{text}  {count}"
