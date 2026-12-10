"""Edge resizing for the frameless window.

The window has no native frame, so the outermost widget keeps a few pixels of
margin that act as the resize border. Dragging there hands the resize to the
window manager with ``startSystemResize``, which keeps snapping, aero shake and
multi-monitor behaviour exactly as Windows provides them.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QWidget

from pulse.config.constants import RESIZE_MARGIN

_CURSORS: dict[Qt.Edge, Qt.CursorShape] = {
    Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
    Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
    Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
}


class ResizeFrame(QWidget):
    """Outer container whose margin strip resizes the window."""

    def __init__(self, *, margin: int = RESIZE_MARGIN, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("WindowFrame")
        self._margin = margin
        self._enabled = True
        self.setMouseTracking(True)

    def set_resizing_enabled(self, enabled: bool) -> None:
        """Disable while maximised, where edge dragging makes no sense."""
        self._enabled = enabled
        if not enabled:
            self.unsetCursor()

    # ------------------------------------------------------------ hit testing

    def _edges_at(self, position: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if not self._enabled:
            return edges
        if position.x() <= self._margin:
            edges |= Qt.Edge.LeftEdge
        elif position.x() >= self.width() - self._margin:
            edges |= Qt.Edge.RightEdge
        if position.y() <= self._margin:
            edges |= Qt.Edge.TopEdge
        elif position.y() >= self.height() - self._margin:
            edges |= Qt.Edge.BottomEdge
        return edges

    @staticmethod
    def _cursor_for(edges: Qt.Edge) -> Qt.CursorShape | None:
        horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horizontal and vertical:
            top = bool(edges & Qt.Edge.TopEdge)
            left = bool(edges & Qt.Edge.LeftEdge)
            if top == left:
                return Qt.CursorShape.SizeFDiagCursor
            return Qt.CursorShape.SizeBDiagCursor
        if horizontal:
            return Qt.CursorShape.SizeHorCursor
        if vertical:
            return Qt.CursorShape.SizeVerCursor
        return None

    # ------------------------------------------------------------- Qt events

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        cursor = self._cursor_for(self._edges_at(event.position().toPoint()))
        if cursor is None:
            self.unsetCursor()
        else:
            self.setCursor(cursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            edges = self._edges_at(event.position().toPoint())
            if edges:
                handle = self.window().windowHandle()
                if handle is not None:
                    handle.startSystemResize(edges)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt naming
        self.unsetCursor()
        super().leaveEvent(event)
