"""A short fade when the shell swaps pages.

Nothing moves and nothing is delayed: the incoming page is already laid out
and interactive, and only its opacity is animated. A transition that made the
user wait would be worse than none, so this one is brief and is skipped
entirely when the same page is re-shown.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

#: Long enough to read as a transition, short enough never to be in the way.
FADE_MS = 130


class PageFade:
    """Fades a widget in, reusing one effect and one animation per page."""

    def __init__(self, page: QWidget) -> None:
        self._effect = QGraphicsOpacityEffect(page)
        self._effect.setOpacity(1.0)
        page.setGraphicsEffect(self._effect)
        # The effect is disabled while idle: a live opacity effect forces the
        # whole page through an offscreen buffer on every repaint.
        self._effect.setEnabled(False)

        self._animation = QPropertyAnimation(self._effect, b"opacity", page)
        self._animation.setDuration(FADE_MS)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self.settle)

    def play(self) -> None:
        """Fade the page in from nothing."""
        self.settle()
        self._effect.setEnabled(True)
        self._animation.start()

    def settle(self) -> None:
        """Return the page to full opacity and stop buffering it.

        Called when the fade ends, and again before any new fade starts. A
        half-finished animation must never be able to leave a page dimmed or
        invisible, so the resting state is restored explicitly rather than
        being whatever value the animation last wrote.
        """
        self._animation.stop()
        self._effect.setOpacity(1.0)
        self._effect.setEnabled(False)
