"""The activity feed: everything that has been recorded, filtered and sorted.

The page renders what :class:`~pulse.services.activity_service.ActivityService`
returns and nothing else. Two different kinds of emptiness are distinguished,
because they call for different words: a history with no records at all, and a
filter that happens to match none of them.
"""

from __future__ import annotations

from datetime import date
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_duration, format_relative_date
from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.models import Activity
from pulse.services.activity_service import (
    PERIOD_CHOICES,
    SORT_CHOICES,
    ActivityFeed,
    FeedFilter,
)
from pulse.services.catalog import ACTIVITY_TYPES
from pulse.services.registry import Services
from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.chip import FilterChip
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, divider, hbox, vbox
from pulse.ui.widgets.search_field import SearchField
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.stat_tile import StatTile
from pulse.ui.widgets.responsive_grid import build_responsive_grid

logger = get_logger(__name__)

#: Rows drawn in one go. Every row is a couple of dozen widgets, and a
#: student with years of records has thousands of them: drawing the lot
#: keeps the window still for seconds. A page at a time appears at once,
#: and "Show more" adds the next page.
_PAGE_ROWS: Final[int] = 40
#: The most rows the page will hold at once, however many times "Show more"
#: is pressed. Past this the filters are the better tool, and the page says so.
_MAX_ROWS: Final[int] = 400


class ActivityPage(BasePage):
    """Browse, record, edit and delete activities."""

    #: Something was written, so other pages should re-read.
    data_changed = Signal()

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        services: Services,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec, theme, parent=parent)
        self._services = services
        self._filter = FeedFilter()
        self._feed: ActivityFeed | None = None
        #: How many rows the feed is currently showing.
        self._shown = _PAGE_ROWS
        self._chips: list[FilterChip] = []

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        # Redrawing the feed is real work once there are years of records, and
        # coming back to a page nobody has written to since is the common
        # case, so it is only redrawn when something has changed.
        if self.records_changed_since_drawn(self._services.data.db.revision):
            self.reload()

    def _reset_paging(self) -> None:
        """A new filter is a new list, so it starts at the first page again."""
        self._shown = _PAGE_ROWS

    def reload(self) -> None:
        """Re-read the feed with the current filter and redraw the list."""
        self._feed = self._services.activity.feed(self._filter)
        self._render_summary(self._feed)
        self._render_rows(self._feed)
        self._sync_controls(self._feed)
        self.mark_drawn(self._services.data.db.revision)

    # --------------------------------------------------------- page scaffold

    def _build_static(self) -> None:
        """Build the parts that never change, once."""
        self._header = PageHeader(
            self.spec.title,
            eyebrow=self.spec.label,
            description="Everything you have recorded, newest first.",
            shell=self.spec,
            parent=self,
        )
        record = QPushButton("Record activity", self)
        record.setObjectName("PrimaryButton")
        record.setCursor(Qt.CursorShape.PointingHandCursor)
        record.clicked.connect(lambda: self.open_record_dialog())
        self._header.add_action(record)
        self.add_widget(self._header)

        self._summary_host = QFrame(self)
        self._summary_layout = vbox(self._summary_host, margins=0, spacing=0)
        self.add_widget(self._summary_host)

        self.add_widget(self._build_toolbar())

        self._list_host = QFrame(self)
        self._list_layout = vbox(self._list_host, margins=0, spacing=self.theme.metrics.card_gap)
        self.add_widget(self._list_host)
        self.add_stretch()

    def _build_toolbar(self) -> QWidget:
        bar = QFrame(self)
        bar.setObjectName("Toolbar")
        padding = self.theme.metrics.card_padding - 4
        layout = vbox(bar, margins=padding, spacing=11)

        # Search, then the selectors, then the type chips, each on its own line.
        # A 1024-pixel window leaves the page about 760 pixels once the sidebar
        # is taken out, which is less than the two selectors and eight chips
        # need side by side, and the page cannot scroll sideways to reach them.
        self._search = SearchField(self.theme, placeholder="Search activities", parent=bar)
        self._search.setMinimumWidth(180)
        self._search.query_changed.connect(self._on_search)
        layout.addWidget(self._search)

        selectors = FlowRow(horizontal_spacing=10, vertical_spacing=8, parent=bar)
        self._period = SegmentedControl(PERIOD_CHOICES, current="all", parent=bar)
        self._period.changed.connect(self._on_period)

        self._sort = SegmentedControl(SORT_CHOICES, current="newest", parent=bar)
        self._sort.changed.connect(self._on_sort)
        selectors.add_widgets([self._period, self._sort])
        layout.addWidget(selectors)

        chips = FlowRow(horizontal_spacing=7, vertical_spacing=7, parent=bar)
        chips.add_widget(styled_label("TYPE", "ToolbarLabel", parent=bar))
        counts = self._services.activity.type_counts()
        for info in ACTIVITY_TYPES:
            count = counts.get(info.key, 0)
            chip = FilterChip(info.label, value=info.key, count=count or None, parent=bar)
            chip.setEnabled(count > 0)
            chip.setToolTip(
                f"Show only {info.label.lower()} activities"
                if count
                else f"No {info.label.lower()} activities recorded yet"
            )
            chip.clicked.connect(lambda _checked=False, key=info.key: self._on_type(key))
            chips.add_widget(chip)
            self._chips.append(chip)

        self._clear = QPushButton("Clear filters", bar)
        self._clear.setObjectName("LinkButton")
        self._clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear.clicked.connect(self._on_clear)
        chips.add_widget(self._clear)
        layout.addWidget(chips)
        return bar

    # -------------------------------------------------------------- rendering

    def _render_summary(self, feed: ActivityFeed) -> None:
        clear_layout(self._summary_layout)
        if not feed.has_records:
            return

        summary = feed.summary
        tiles: list[QWidget] = [
            StatTile(
                "Shown",
                str(summary.count),
                hint="Activities matching the filters",
                theme=self.theme,
                icon_name="activity",
                parent=self,
            ),
            StatTile(
                "Total time",
                format_duration(summary.total_minutes) if summary.total_minutes else "0 min",
                theme=self.theme,
                icon_name="timer",
                parent=self,
            ),
            StatTile(
                "Average",
                format_duration(summary.average_minutes) if summary.count else "-",
                hint="Per session",
                theme=self.theme,
                icon_name="target",
                parent=self,
            ),
            StatTile(
                "Active days",
                str(summary.active_days),
                theme=self.theme,
                icon_name="calendar-days",
                parent=self,
            ),
        ]
        if summary.total_distance_km:
            tiles.append(
                StatTile(
                    "Distance",
                    f"{summary.total_distance_km:g}",
                    unit="km",
                    theme=self.theme,
                    icon_name="route",
                    parent=self,
                )
            )
        self._summary_layout.addWidget(
            build_responsive_grid(
                tiles,
                columns=len(tiles),
                min_item_width=168,
                gap=self.theme.metrics.grid_gap,
                parent=self,
            )
        )

    def _render_rows(self, feed: ActivityFeed) -> None:
        clear_layout(self._list_layout)

        if not feed.has_records:
            self._list_layout.addWidget(self._nothing_recorded())
            return
        if feed.is_empty:
            self._list_layout.addWidget(self._nothing_matches())
            return

        limit = min(self._shown, _MAX_ROWS)
        rendered = 0
        stopped_early = False
        for group in feed.groups:
            if rendered >= limit:
                stopped_early = True
                break
            if group.label:
                self._list_layout.addWidget(self._day_heading(group))
            for activity in group.activities:
                if rendered >= limit:
                    stopped_early = True
                    break
                row = ActivityRow(activity, self.theme, show_actions=True, parent=self)
                row.edit_requested.connect(self._edit)
                row.delete_requested.connect(self._delete)
                self._list_layout.addWidget(row)
                rendered += 1

        if not stopped_early:
            return

        total = feed.summary.count
        self._list_layout.addWidget(
            caption(
                f"Showing {rendered} of {total} activities.",
                parent=self,
                wrap=True,
            )
        )
        if limit >= _MAX_ROWS:
            self._list_layout.addWidget(
                caption(
                    f"That is as many as this page shows at once. Narrow the "
                    f"filters to reach the rest - every one of the {total} is "
                    "still stored.",
                    parent=self,
                    wrap=True,
                )
            )
            return
        more = QPushButton(
            f"Show {min(_PAGE_ROWS, _MAX_ROWS - rendered, total - rendered)} more", self
        )
        more.setObjectName("GhostButton")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(self._show_more)
        self._list_layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

    def _show_more(self) -> None:
        """Draw the next page of rows, keeping the ones already there."""
        self._shown = min(self._shown + _PAGE_ROWS, _MAX_ROWS)
        if self._feed is not None:
            self._render_rows(self._feed)

    def _day_heading(self, group) -> QWidget:
        host = QFrame(self)
        layout = hbox(host, margins=(2, 6, 2, 0), spacing=10)
        layout.addWidget(styled_label(group.label, "FeedDayHeading", parent=host))
        detail = format_duration(group.total_minutes)
        if group.total_distance_km:
            detail += f"  -  {group.total_distance_km:g} km"
        layout.addWidget(styled_label(detail, "FeedDayMeta", parent=host))
        layout.addStretch(1)
        layout.addWidget(divider(parent=host), 1)
        return host

    def _nothing_recorded(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "No activity recorded yet",
                "Record your first walk, run, training session or study break. "
                "Pulse stores it on this device and starts building your history, "
                "your weekly chart and your suggestions from it.",
                theme=self.theme,
                icon_name="activity",
                action_text="Record activity",
                on_action=lambda: self.open_record_dialog(),
                parent=self,
            )
        )
        return card

    def _nothing_matches(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "Nothing matches these filters",
                f"You have {self._feed.total_stored if self._feed else 0} activities "
                "recorded, but none of them match what you have selected.",
                theme=self.theme,
                icon_name="filter",
                action_text="Clear filters",
                on_action=self._on_clear,
                parent=self,
            )
        )
        return card

    def _sync_controls(self, feed: ActivityFeed) -> None:
        for chip in self._chips:
            chip.setChecked(chip.value in feed.filter.types)
        self._clear.setVisible(feed.filter.is_narrowed)
        self._period.set_current(feed.filter.period)
        self._sort.set_current(feed.filter.sort)

        total = feed.total_stored
        if total:
            self._header.set_description(
                f"{total} {'activity' if total == 1 else 'activities'} recorded, "
                "all stored on this device."
            )

    # --------------------------------------------------------------- filters

    def _on_search(self, text: str) -> None:
        self._filter = self._filter.with_search(text)
        self._reset_paging()
        self.reload()

    def _on_period(self, period: str) -> None:
        self._filter = self._filter.with_period(period)
        self._reset_paging()
        self.reload()

    def _on_sort(self, sort: str) -> None:
        self._filter = self._filter.with_sort(sort)
        self._reset_paging()
        self.reload()

    def _on_type(self, key: str) -> None:
        self._filter = self._filter.with_type_toggled(key)
        self._reset_paging()
        self.reload()

    def _on_clear(self) -> None:
        self._filter = self._filter.cleared()
        self._search.clear()
        self.reload()

    # ------------------------------------------------------- external entry

    def show_day(self, day: date) -> None:
        """Narrow the feed to one day (used when a chart bar is clicked)."""
        # One day is a window rather than one of the standard periods, so the
        # rows are read directly and the toolbar is reset to match.
        self._filter = FeedFilter(sort=self._filter.sort)
        self._search.clear()
        self._feed = self._services.activity.feed(self._filter)
        self._sync_controls(self._feed)
        self._render_summary(self._feed)
        clear_layout(self._list_layout)
        activities = self._services.data.activities.list_for_date(day)
        if not activities:
            self._list_layout.addWidget(self._nothing_recorded())
            return
        heading = QFrame(self)
        layout = hbox(heading, margins=(2, 6, 2, 0), spacing=10)
        layout.addWidget(
            styled_label(format_relative_date(day), "FeedDayHeading", parent=heading)
        )
        layout.addStretch(1)
        back = QPushButton("Show everything", heading)
        back.setObjectName("LinkButton")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self._on_clear)
        layout.addWidget(back)
        self._list_layout.addWidget(heading)
        for activity in activities:
            row = ActivityRow(activity, self.theme, show_actions=True, parent=self)
            row.edit_requested.connect(self._edit)
            row.delete_requested.connect(self._delete)
            self._list_layout.addWidget(row)

    def reveal_record(self, record_id: int) -> None:
        """Bring one activity into view, from a search result."""
        activity = self._services.activity.get(record_id)
        if activity is None:
            return
        self.show_day(activity.occurred_on)

    # ----------------------------------------------------------------- edits

    def open_record_dialog(self, suggestion: object | None = None) -> None:
        """Record a new activity, optionally pre-filled from a suggestion."""
        dialog = ActivityDialog(
            self.theme,
            suggestion=suggestion if suggestion is not None else None,
            parent=self.window(),
        )
        if dialog.exec():
            self._save(dialog.result_activity())
        dialog.deleteLater()

    def _edit(self, record_id: int) -> None:
        activity = self._services.activity.get(record_id)
        if activity is None:
            return
        dialog = ActivityDialog(self.theme, activity=activity, parent=self.window())
        if dialog.exec():
            self._save(dialog.result_activity(), updating=True)
        dialog.deleteLater()

    def _delete(self, record_id: int) -> None:
        activity = self._services.activity.get(record_id)
        if activity is None:
            return
        if not confirm(
            self.theme,
            title="Delete this activity?",
            question=(
                f'"{activity.title}" on {format_relative_date(activity.occurred_on)} '
                "will be removed from your history. This cannot be undone."
            ),
            parent=self.window(),
        ):
            return
        if self._services.activity.delete(record_id):
            self.reload()
            self.data_changed.emit()

    def _save(self, activity: Activity, *, updating: bool = False) -> None:
        """Write an activity, reporting a failure instead of losing it."""
        try:
            if updating:
                self._services.activity.update(activity)
            else:
                self._services.activity.add(activity)
        except PulseError as exc:
            logger.exception("Could not save the activity")
            self._show_save_error(exc)
            return
        self.reload()
        self.data_changed.emit()

    def _show_save_error(self, error: PulseError) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning(
            self.window(),
            "Pulse could not save that activity",
            f"{error}\n\nYour other records have not been changed.",
        )
