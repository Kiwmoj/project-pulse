"""The frame every Pulse dialog is built on."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QDialog, QFrame, QPushButton, QVBoxLayout, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox


class PulseDialog(QDialog):
    """A frameless modal with a header, a body and a footer.

    Subclasses fill :attr:`body` and implement :meth:`validate` and
    :meth:`result_value`. The primary button stays the default button, so
    Enter submits and Escape cancels, as in any other dialog the student has
    used.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        title: str,
        subtitle: str = "",
        submit_text: str = "Save",
        width: int = 460,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setModal(True)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(width)

        outer: QVBoxLayout = vbox(self, margins=0, spacing=0)
        self._frame = QFrame(self)
        self._frame.setObjectName("DialogFrame")
        outer.addWidget(self._frame)

        frame_layout: QVBoxLayout = vbox(self._frame, margins=0, spacing=0)
        padding = theme.metrics.card_padding

        # ------------------------------------------------------------ header
        header = QFrame(self._frame)
        header.setObjectName("DialogHeader")
        header_layout = hbox(header, margins=(padding, padding - 4, padding - 8, padding - 6), spacing=10)
        text = vbox(spacing=2)
        text.addWidget(styled_label(title, "DialogHeading", parent=header))
        if subtitle:
            text.addWidget(styled_label(subtitle, "DialogSubheading", parent=header, wrap=True))
        header_layout.addLayout(text, 1)
        close = IconButton("close", theme, tooltip="Close", size=15, parent=header)
        close.clicked.connect(self.reject)
        header_layout.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self._header = header
        frame_layout.addWidget(header)

        # -------------------------------------------------------------- body
        body_host = QFrame(self._frame)
        self.body: QVBoxLayout = vbox(body_host, margins=padding, spacing=12)
        frame_layout.addWidget(body_host, 1)

        # ------------------------------------------------------------ footer
        footer = QFrame(self._frame)
        footer.setObjectName("DialogFooter")
        footer_layout = hbox(footer, margins=(padding, padding - 8, padding, padding - 8), spacing=8)
        self._message = styled_label("", "FieldError", parent=footer, wrap=True)
        self._message.setVisible(False)
        footer_layout.addWidget(self._message, 1)

        cancel = QPushButton("Cancel", footer)
        cancel.setObjectName("GhostButton")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        footer_layout.addWidget(cancel)

        self._submit = QPushButton(submit_text, footer)
        self._submit.setObjectName("PrimaryButton")
        self._submit.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit.setDefault(True)
        self._submit.setAutoDefault(True)
        self._submit.clicked.connect(self._try_accept)
        footer_layout.addWidget(self._submit)
        frame_layout.addWidget(footer)

    # ------------------------------------------------------------- behaviour

    def validate(self) -> list[str]:
        """Return a list of problems. An empty list means the form is valid."""
        return []

    def _try_accept(self) -> None:
        problems = self.validate()
        if problems:
            self.show_message(problems[0])
            return
        self.accept()

    def show_message(self, text: str) -> None:
        """Show a single problem beside the footer buttons."""
        self._message.setText(text)
        self._message.setVisible(bool(text))

    def clear_message(self) -> None:
        self.show_message("")

    # -------------------------------------------------------------- dragging

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton and self._header.underMouse():
            window = self.windowHandle()
            if window is not None:
                window.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt naming
        """Enter submits from anywhere except a multi-line field."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focus = self.focusWidget()
            if focus is not None and focus.metaObject().className() in {
                "QPlainTextEdit",
                "QTextEdit",
            }:
                super().keyPressEvent(event)
                return
            self._try_accept()
            event.accept()
            return
        super().keyPressEvent(event)
