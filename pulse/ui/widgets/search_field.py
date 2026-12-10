"""The search input used in the header and above the activity feed."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget

from pulse.ui.theme.theme_manager import ThemeManager

#: Typing pause before a search runs, so each keystroke is not a query.
_DEBOUNCE_MS = 180


class SearchField(QLineEdit):
    """A search box that reports its text once typing settles.

    ``Escape`` clears the field and gives focus back, which is what every
    search box the student has used already does.
    """

    #: Text to search for, after the typing pause.
    query_changed = Signal(str)
    #: Enter was pressed.
    submitted = Signal(str)
    #: The field was cleared or dismissed with Escape.
    dismissed = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        *,
        placeholder: str = "Search",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("SearchField")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)

        self._icon_action = self.addAction(
            theme.icon("search", "muted", 15), QLineEdit.ActionPosition.LeadingPosition
        )
        theme.theme_changed.connect(self._refresh_icon)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DEBOUNCE_MS)
        self._timer.timeout.connect(self._emit_query)

        self.textChanged.connect(self._on_text_changed)
        self.returnPressed.connect(lambda: self.submitted.emit(self.text().strip()))

    def _refresh_icon(self) -> None:
        self._icon_action.setIcon(self._theme.icon("search", "muted", 15))

    def _on_text_changed(self, text: str) -> None:
        if not text:
            self._timer.stop()
            self.query_changed.emit("")
            return
        self._timer.start()

    def _emit_query(self) -> None:
        self.query_changed.emit(self.text().strip())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt naming
        if event.key() == Qt.Key.Key_Escape:
            if self.text():
                self.clear()
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)
