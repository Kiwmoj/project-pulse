"""The results panel that drops under the header's search box."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.services.search_service import SearchResult
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox

#: Width of the dropdown, independent of the field it hangs under.
_PANEL_WIDTH = 420


class _ResultRow(QPushButton):
    """One hit. Checkable only so the keyboard cursor can highlight it."""

    def __init__(
        self,
        result: SearchResult,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.result = result
        self.setObjectName("QuickAction")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        layout = hbox(self, margins=(10, 8, 10, 8), spacing=10)
        glyph = QFrame(self)
        glyph_layout = vbox(glyph, margins=0, spacing=0)
        icon = styled_label("", "BodyText", parent=glyph)
        icon.setPixmap(theme.pixmap(result.icon, result.color_role, 16))
        glyph_layout.addWidget(icon)
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)

        text = vbox(spacing=1)
        text.addWidget(styled_label(result.title, "RowTitle", parent=self))
        text.addWidget(styled_label(result.subtitle, "RowMeta", parent=self))
        layout.addLayout(text, 1)

        layout.addWidget(
            styled_label(result.kind.upper(), "CaptionText", parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

    # ``QPushButton`` sizes itself from its own text and icon and ignores any
    # child layout, so a button built out of widgets would collapse onto
    # itself. Both hints are delegated to the layout instead.
    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        layout = self.layout()
        return layout.minimumSize() if layout is not None else super().minimumSizeHint()


class SearchResultsPopup(QFrame):
    """A keyboard-navigable dropdown of search results.

    It is a ``Popup`` window, so clicking anywhere else dismisses it the way
    every other menu in the system does.
    """

    #: A result was chosen.
    activated = Signal(object)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._rows: list[_ResultRow] = []
        self._cursor = -1

        self.setObjectName("Card")
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setFixedWidth(_PANEL_WIDTH)

        self._layout = vbox(self, margins=8, spacing=4)
        self._message = styled_label("", "CaptionText", parent=self, wrap=True)

    # ------------------------------------------------------------------ state

    def show_results(
        self,
        results: Sequence[SearchResult],
        anchor: QWidget,
        *,
        query: str,
    ) -> None:
        """Rebuild the panel under ``anchor`` and show it."""
        clear_layout(self._layout)
        self._rows = []
        self._cursor = -1

        if results:
            for result in results:
                row = _ResultRow(result, self._theme, parent=self)
                row.clicked.connect(lambda _checked=False, item=result: self._activate(item))
                self._layout.addWidget(row)
                self._rows.append(row)
        else:
            self._message = styled_label(
                f'Nothing recorded matches "{query}".', "CaptionText", parent=self, wrap=True
            )
            self._message.setContentsMargins(6, 8, 6, 8)
            self._layout.addWidget(self._message)

        self.adjustSize()
        below = anchor.mapToGlobal(QPoint(0, anchor.height() + 6))
        # Keep the panel's right edge aligned with the field it belongs to.
        self.move(below.x() + anchor.width() - self.width(), below.y())
        self.show()

    def dismiss(self) -> None:
        self._cursor = -1
        self.hide()

    @property
    def has_results(self) -> bool:
        return bool(self._rows)

    # --------------------------------------------------------------- keyboard

    def move_cursor(self, delta: int) -> None:
        """Move the highlight, wrapping at both ends."""
        if not self._rows:
            return
        self._cursor = (self._cursor + delta) % len(self._rows)
        for index, row in enumerate(self._rows):
            row.setChecked(index == self._cursor)

    def activate_cursor(self) -> bool:
        """Open the highlighted result. ``False`` if nothing is highlighted."""
        if 0 <= self._cursor < len(self._rows):
            self._activate(self._rows[self._cursor].result)
            return True
        if len(self._rows) == 1:
            self._activate(self._rows[0].result)
            return True
        return False

    def _activate(self, result: SearchResult) -> None:
        self.dismiss()
        self.activated.emit(result)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt naming
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.move_cursor(1 if event.key() == Qt.Key.Key_Down else -1)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.activate_cursor():
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
            event.accept()
            return
        super().keyPressEvent(event)
