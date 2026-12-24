"""The custom application header.

The window is frameless, so this bar is both the page header and the title
bar: it shows where the student is, carries global search, the date and the
local profile, and owns the window controls. Dragging it moves the window
through the OS rather than by moving geometry by hand, which keeps snapping
and multi-monitor behaviour native.

The notice area next to the date is hidden until something has actually
happened - a bell that can never ring is decoration, and for most of this
application nothing rings. Syncing is the exception: see
:mod:`pulse.ui.widgets.notice_button`.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_full_date, format_short_date, today
from pulse.services.search_service import SearchService
from pulse.ui.navigation import PageSpec
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.notice_button import Notice, NoticeButton
from pulse.ui.widgets.profile_button import ProfileButton
from pulse.ui.widgets.search_field import SearchField
from pulse.ui.widgets.search_popup import SearchResultsPopup

#: What the header gives up as it narrows, in the order it gives it up.
#: Everything dropped here is written somewhere else on the page - the date
#: heads the content, the page's description is the window's own subtitle -
#: except the search box and the profile, which are never dropped at all:
#: one is the only way to search, and the other is the way to Settings.
_HIDE_DATE_BELOW = 1180
_SHORT_DATE_BELOW = 1060
_HIDE_SUBTITLE_BELOW = 860
_COMPACT_PROFILE_BELOW = 820
_SEARCH_WIDTH = 230
_SEARCH_WIDTH_NARROW = 160
_SEARCH_WIDTH_TIGHT = 118


class WindowButton(QPushButton):
    """An icon-only window control that recolours on hover."""

    def __init__(
        self,
        icon_name: str,
        theme: ThemeManager,
        *,
        close: bool = False,
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._icon_name = icon_name
        self._hover_role = "primary" if not close else "on_accent"
        self.setObjectName("WindowCloseButton" if close else "WindowButton")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setIconSize(QSize(15, 15))
        self.setToolTip(tooltip)
        self._apply_icon("muted")
        theme.theme_changed.connect(lambda: self._apply_icon("muted"))

    def set_icon_name(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._apply_icon("muted")

    def _apply_icon(self, role: str) -> None:
        self.setIcon(self._theme.icon(self._icon_name, role, 15))

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt naming
        self._apply_icon(self._hover_role)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt naming
        self._apply_icon("muted")
        super().leaveEvent(event)


class HeaderBar(QFrame):
    """Title bar, page context, global search and the local profile."""

    minimise_requested = Signal()
    maximise_toggled = Signal()
    close_requested = Signal()
    #: Open a page (from the profile control).
    page_requested = Signal(str)
    #: A search result was chosen. Carries a
    #: :class:`~pulse.services.search_service.SearchResult`.
    result_activated = Signal(object)
    #: The notice area was clicked. Carries a
    #: :class:`~pulse.ui.widgets.notice_button.Notice`.
    notice_activated = Signal(object)

    def __init__(
        self,
        theme: ThemeManager,
        search: SearchService,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._search = search
        self.setObjectName("HeaderBar")
        self.setFixedHeight(theme.metrics.header_height)

        layout = hbox(self, margins=(theme.metrics.page_margin - 8, 6, 8, 6), spacing=12)

        text_column = vbox(spacing=0)
        self._title = styled_label("", "HeaderTitle", parent=self)
        self._subtitle = styled_label("", "HeaderMeta", parent=self)
        text_column.addWidget(self._title)
        text_column.addWidget(self._subtitle)
        layout.addLayout(text_column, 1)

        self._search_field = SearchField(theme, placeholder="Search", parent=self)
        self._search_field.setToolTip("Search your activities and schedule  (Ctrl+K)")
        self._search_field.setFixedWidth(_SEARCH_WIDTH)
        self._search_field.query_changed.connect(self._run_search)
        self._search_field.submitted.connect(self._submit_search)
        self._search_field.dismissed.connect(self._dismiss_search)
        self._search_field.installEventFilter(self)
        layout.addWidget(self._search_field)

        self._popup = SearchResultsPopup(theme, parent=self)
        self._popup.activated.connect(self._on_result)

        self._date = styled_label(format_full_date(today()), "HeaderMeta", parent=self)
        layout.addWidget(self._date)

        self._notices = NoticeButton(theme, parent=self)
        self._notices.activated.connect(self.notice_activated.emit)
        layout.addWidget(self._notices)

        self._profile = ProfileButton(theme, parent=self)
        self._profile.page_requested.connect(self.page_requested.emit)
        layout.addWidget(self._profile)

        self._minimise = WindowButton("minimise", theme, tooltip="Minimise", parent=self)
        self._maximise = WindowButton("maximise", theme, tooltip="Maximise", parent=self)
        self._close = WindowButton(
            "close", theme, close=True, tooltip="Close Pulse (Ctrl+Q)", parent=self
        )

        self._minimise.clicked.connect(self.minimise_requested.emit)
        self._maximise.clicked.connect(self.maximise_toggled.emit)
        self._close.clicked.connect(self.close_requested.emit)

        controls = hbox(spacing=2)
        for button in (self._minimise, self._maximise, self._close):
            controls.addWidget(button)
        layout.addLayout(controls)

    # ----------------------------------------------------------------- state

    def set_page(self, spec: PageSpec) -> None:
        self._title.setText(spec.title)
        self._subtitle.setText(spec.subtitle)

    def set_profile_name(self, display_name: str) -> None:
        self._profile.set_profile(display_name)

    def refresh_date(self) -> None:
        """Re-read the date, so a session left open overnight stays correct."""
        self._apply_date_format()

    def set_maximised(self, maximised: bool) -> None:
        self._maximise.set_icon_name("restore" if maximised else "maximise")
        self._maximise.setToolTip("Restore" if maximised else "Maximise")

    def set_notices(self, notices: tuple[Notice, ...] | list[Notice]) -> None:
        """Show these in the notice area, or hide it when there are none."""
        self._notices.set_notices(notices)

    @property
    def notice_button(self) -> NoticeButton:
        return self._notices

    def focus_search(self) -> None:
        """Put the cursor in the search box (Ctrl+K)."""
        self._search_field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._search_field.selectAll()

    # ---------------------------------------------------------------- search

    def _run_search(self, query: str) -> None:
        if not query:
            self._popup.dismiss()
            return
        self._popup.show_results(self._search.search(query), self._search_field, query=query)
        self._search_field.setFocus(Qt.FocusReason.OtherFocusReason)

    def _submit_search(self, query: str) -> None:
        if not query:
            return
        if self._popup.isVisible() and self._popup.activate_cursor():
            return
        results = self._search.search(query)
        if len(results) == 1:
            self._on_result(results[0])
            return
        self._popup.show_results(results, self._search_field, query=query)

    def _dismiss_search(self) -> None:
        self._popup.dismiss()

    def _on_result(self, result: object) -> None:
        self._popup.dismiss()
        self._search_field.clear()
        self.result_activated.emit(result)

    def eventFilter(self, watched: object, event: QEvent) -> bool:  # noqa: N802 - Qt naming
        """Let the arrow keys drive the popup while the field keeps focus."""
        if watched is self._search_field and event.type() == QEvent.Type.KeyPress:
            assert isinstance(event, QKeyEvent)
            if self._popup.isVisible() and event.key() in (
                Qt.Key.Key_Down,
                Qt.Key.Key_Up,
            ):
                self._popup.move_cursor(1 if event.key() == Qt.Key.Key_Down else -1)
                return True
        return super().eventFilter(watched, event)

    # ------------------------------------------------------------ responsive

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        width = event.size().width()
        self._date.setVisible(width >= _HIDE_DATE_BELOW)
        self._apply_date_format()
        self._subtitle.setVisible(width >= _HIDE_SUBTITLE_BELOW)
        if width >= _SHORT_DATE_BELOW:
            search_width = _SEARCH_WIDTH
        elif width >= _COMPACT_PROFILE_BELOW:
            search_width = _SEARCH_WIDTH_NARROW
        else:
            search_width = _SEARCH_WIDTH_TIGHT
        self._search_field.setFixedWidth(search_width)
        self._profile.set_compact(width < _COMPACT_PROFILE_BELOW)

    def _apply_date_format(self) -> None:
        day = today()
        self._date.setText(
            format_full_date(day) if self.width() >= _SHORT_DATE_BELOW else format_short_date(day)
        )

    # ------------------------------------------------------------- dragging

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window().windowHandle()
            if window is not None:
                window.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximise_toggled.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
