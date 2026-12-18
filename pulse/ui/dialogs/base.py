"""The frame every Pulse dialog is built on."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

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
        show_header: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._sized = False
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
        # A screen that leads with its own large heading does not want a
        # second, smaller one in a bar above it. The title is still set on the
        # window, so the task bar and screen readers have it.
        header.setVisible(show_header)

        # -------------------------------------------------------------- body
        # The body scrolls. A form with a dozen fields is taller than a
        # 768-pixel laptop screen, and a dialog that runs off the bottom
        # takes its Save button with it; the header and footer stay put so
        # the buttons are always reachable.
        body_host = QFrame(self._frame)
        self._body_host = body_host
        self.body: QVBoxLayout = vbox(body_host, margins=padding, spacing=12)
        self._body_scroll = QScrollArea(self._frame)
        self._body_scroll.setObjectName("DialogBody")
        self._body_scroll.setWidgetResizable(True)
        self._body_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._body_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._body_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._body_scroll.setWidget(body_host)
        frame_layout.addWidget(self._body_scroll, 1)

        # ------------------------------------------------------------ footer
        footer = QFrame(self._frame)
        footer.setObjectName("DialogFooter")
        footer_layout = hbox(footer, margins=(padding, padding - 8, padding, padding - 8), spacing=8)
        self._message = styled_label("", "FieldError", parent=footer, wrap=True)
        self._message.setVisible(False)
        footer_layout.addWidget(self._message, 1)

        # Held, so a dialog whose own buttons already say "do nothing" can
        # hide it. Two controls that mean the same thing is one more decision
        # than the person came here to make.
        self._cancel = QPushButton("Cancel", footer)
        self._cancel.setObjectName("GhostButton")
        self._cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel.clicked.connect(self.reject)
        footer_layout.addWidget(self._cancel)

        self._submit = QPushButton(submit_text, footer)
        self._submit.setObjectName("PrimaryButton")
        self._submit.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit.setDefault(True)
        self._submit.setAutoDefault(True)
        self._submit.clicked.connect(self._try_accept)
        footer_layout.addWidget(self._submit)
        self._footer = footer
        frame_layout.addWidget(footer)

    # ----------------------------------------------------------------- size

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        """As tall as the form needs, but never taller than the screen.

        ``QScrollArea`` asks for a nominal size of its own, so the height is
        worked out from the pieces: the body's own height when it fits, and
        the screen's when it does not.
        """
        body = self._body_host.sizeHint()
        wanted = (
            self._header.sizeHint().height()
            + body.height()
            + self._footer.sizeHint().height()
        )
        width = max(super().sizeHint().width(), body.width(), self.minimumWidth())
        return QSize(width, min(wanted, self._room_on_screen()))

    def fit(self) -> None:
        """Resize to what the contents actually need.

        Use this rather than adjustSize() anywhere a dialog changes shape -
        showing a field, hiding a section. Qt caps adjustSize() at two thirds
        of the screen for a top-level widget, so calling it after the dialog
        has settled shrinks it back and puts a scrollbar on a form that had
        room. sizeHint() already refuses to exceed 90% of the screen.
        """
        if self._sized:
            self.resize(self.sizeHint())

    def showEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        """Settle the size once, the first time the dialog is shown."""
        super().showEvent(event)  # type: ignore[arg-type]
        if self._sized:
            return
        self._sized = True
        # Deferred by one turn of the event loop. At showEvent the body has
        # not been laid out yet, so sizeHint() is an underestimate and the
        # dialog settles smaller than its own contents - which shows up as a
        # scrollbar on a form that plainly had room.
        #
        # resize(), not adjustSize(): Qt caps adjustSize() at two thirds of
        # the screen for a top-level widget. sizeHint() already refuses to
        # exceed 90% of the screen, which is the limit that matters.
        QTimer.singleShot(0, lambda: self.resize(self.sizeHint()))


    def _room_on_screen(self) -> int:
        """How tall a dialog may be on the screen it is opening on."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:  # pragma: no cover - there is always a screen
            return 720
        # Leave a margin so the dialog never sits edge to edge with the
        # taskbar, and so it is obviously a dialog rather than a window.
        return max(360, int(screen.availableGeometry().height() * 0.9))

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
