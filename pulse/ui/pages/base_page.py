"""The page container every page is built on."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLayout, QVBoxLayout, QWidget

from pulse.core.datetime_utils import today as today_date
from pulse.ui.navigation import PageSpec
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.layout_helpers import clear_layout, vbox
from pulse.ui.widgets.scroll_page import ScrollPage


class BasePage(QWidget):
    """A scrollable page with the application's standard margins.

    Subclasses build their content into :attr:`body`. ``on_show`` is called by
    the main window each time the page is displayed, which is where a page
    re-reads data it should not cache.
    """

    #: Ask the shell to switch to another page (quick actions use this).
    navigate_requested = Signal(str)

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._spec = spec
        self._theme = theme
        #: The database revision the page's contents were drawn from.
        self._drawn_at = -1
        #: The day they were drawn on, so "Today" cannot go stale overnight.
        self._drawn_on: date | None = None
        self.setObjectName(f"Page_{spec.key}")

        metrics = theme.metrics
        outer: QVBoxLayout = vbox(self, margins=0, spacing=0)
        self._scroll = ScrollPage(
            margins=(metrics.page_margin, metrics.page_margin - 6, metrics.page_margin, metrics.page_margin),
            spacing=metrics.section_gap,
            parent=self,
        )
        outer.addWidget(self._scroll)

    # ------------------------------------------------------------- accessors

    @property
    def spec(self) -> PageSpec:
        return self._spec

    @property
    def theme(self) -> ThemeManager:
        return self._theme

    @property
    def body(self) -> QVBoxLayout:
        return self._scroll.layout_box

    # --------------------------------------------------------------- helpers

    def add_widget(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout: QLayout, stretch: int = 0) -> QLayout:
        self.body.addLayout(layout, stretch)
        return layout

    def add_stretch(self, stretch: int = 1) -> None:
        self.body.addStretch(stretch)

    def clear_body(self) -> None:
        clear_layout(self.body)

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        """Called when the page becomes visible. Override to refresh data."""

    # ------------------------------------------------------- re-reading work

    def records_changed_since_drawn(self, revision: int) -> bool:
        """Whether this page's contents could have gone out of date.

        Re-reading and rebuilding a page costs real time once a student has
        years of records, and switching back to a page that nobody has
        written to since is the common case. The counter only ever rises on
        a write, so the worst this can do is redraw a page that did not
        need it. The day is checked as well: a page left open overnight
        says "Today" about yesterday otherwise.
        """
        return revision != self._drawn_at or today_date() != self._drawn_on

    def mark_drawn(self, revision: int) -> None:
        """Record the state of the database this page's contents came from."""
        self._drawn_at = revision
        self._drawn_on = today_date()

    def on_hide(self) -> None:
        """Called when the page is navigated away from."""
