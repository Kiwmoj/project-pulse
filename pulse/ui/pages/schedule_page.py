"""My Schedule: the weekly timetable as a calendar.

Two views over the same records. The week grid shows the shape of the week
and draws clashes side by side; the day view is the agenda for one day, with
the free time between commitments called out, because that free time is what
the Command Center's suggestions are built from.
"""

from __future__ import annotations

from datetime import time, timedelta
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import (
    DAY_NAMES,
    day_name,
    format_duration,
    format_full_date,
    today,
)
from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.models import SchoolScheduleEntry
from pulse.services.registry import Services
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.schedule_dialog import ScheduleDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.calendar import WeekCalendar, WeekHeader
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.stat_tile import StatTile
from pulse.ui.widgets.timeline import DayTimeline

logger = get_logger(__name__)

_VIEWS: Final[tuple[tuple[str, str], ...]] = (("Week", "week"), ("Day", "day"))


class SchedulePage(BasePage):
    """View and edit the recurring weekly schedule."""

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
        self._view = "week"
        self._selected_day = today().weekday()
        self._reference = today()

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        """Re-read the timetable and redraw the active view."""
        week = self._services.schedule.week(self._reference)
        self._render_summary(week)
        self._render_view(week)
        count = week.entry_count
        self._header.set_description(
            f"{count} weekly {'commitment' if count == 1 else 'commitments'}, "
            "repeating every week."
            if count
            else "Add your lessons, study periods, practices and clubs."
        )

    # --------------------------------------------------------- page scaffold

    def _build_static(self) -> None:
        self._header = PageHeader(
            self.spec.title,
            eyebrow=self.spec.label,
            description="Lessons, study periods and everything else that repeats each week.",
            shell=self.spec,
            parent=self,
        )
        add = QPushButton("Add commitment", self)
        add.setObjectName("PrimaryButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(lambda: self.open_entry_dialog())
        self._header.add_action(add)
        self.add_widget(self._header)

        self._summary_host = QFrame(self)
        self._summary_layout = vbox(self._summary_host, margins=0, spacing=0)
        self.add_widget(self._summary_host)

        self.add_widget(self._build_toolbar())

        self._view_host = QFrame(self)
        self._view_layout = vbox(self._view_host, margins=0, spacing=self.theme.metrics.card_gap)
        self.add_widget(self._view_host)
        self.add_stretch()

    def _build_toolbar(self) -> QWidget:
        bar = QFrame(self)
        bar.setObjectName("Toolbar")
        padding = self.theme.metrics.card_padding - 6
        layout = hbox(bar, margins=padding, spacing=10)

        self._view_toggle = SegmentedControl(_VIEWS, current=self._view, parent=bar)
        self._view_toggle.changed.connect(self._on_view)
        layout.addWidget(self._view_toggle)

        layout.addWidget(styled_label("", "ToolbarLabel", parent=bar))

        self._previous = IconButton(
            "chevron-left", self.theme, tooltip="Previous week", parent=bar
        )
        self._previous.clicked.connect(lambda: self._shift_week(-1))
        self._next = IconButton("chevron-right", self.theme, tooltip="Next week", parent=bar)
        self._next.clicked.connect(lambda: self._shift_week(1))
        self._range = styled_label("", "RowTitle", parent=bar)
        layout.addWidget(self._previous)
        layout.addWidget(self._range)
        layout.addWidget(self._next)

        self._this_week = QPushButton("This week", bar)
        self._this_week.setObjectName("LinkButton")
        self._this_week.setCursor(Qt.CursorShape.PointingHandCursor)
        self._this_week.clicked.connect(self._reset_week)
        layout.addWidget(self._this_week)

        layout.addStretch(1)

        self._day_picker = SegmentedControl(
            tuple((name[:3], str(index)) for index, name in enumerate(DAY_NAMES)),
            current=str(self._selected_day),
            parent=bar,
        )
        self._day_picker.changed.connect(self._on_day)
        self._day_picker.setVisible(False)
        layout.addWidget(self._day_picker)
        return bar

    # -------------------------------------------------------------- rendering

    def _render_summary(self, week) -> None:
        clear_layout(self._summary_layout)
        if week.is_empty:
            return

        busiest = max(week.days, key=lambda day: day.total_minutes)
        clashes = sum(1 for day in week.days if day.has_clash)
        tiles: list[QWidget] = [
            StatTile(
                "Commitments",
                str(week.entry_count),
                hint="Every week",
                theme=self.theme,
                icon_name="calendar-days",
                parent=self,
            ),
            StatTile(
                "Timetabled",
                format_duration(sum(day.total_minutes for day in week.days)),
                hint="Across the week",
                theme=self.theme,
                icon_name="timer",
                parent=self,
            ),
            StatTile(
                "Busiest day",
                day_name(busiest.day_of_week)[:3] if busiest.total_minutes else "-",
                hint=format_duration(busiest.total_minutes) if busiest.total_minutes else None,
                theme=self.theme,
                icon_name="flame",
                parent=self,
            ),
        ]
        if clashes:
            tiles.append(
                StatTile(
                    "Days with clashes",
                    str(clashes),
                    hint="Drawn side by side",
                    theme=self.theme,
                    icon_name="alert",
                    icon_role="warning",
                    parent=self,
                )
            )
        self._summary_layout.addWidget(
            build_responsive_grid(
                tiles,
                columns=len(tiles),
                min_item_width=180,
                gap=self.theme.metrics.grid_gap,
                parent=self,
            )
        )

    def _render_view(self, week) -> None:
        clear_layout(self._view_layout)
        self._range.setText(
            f"{week.start.strftime('%d %b')} - {week.end.strftime('%d %b %Y')}"
        )
        self._day_picker.setVisible(self._view == "day")

        if week.is_empty:
            self._view_layout.addWidget(self._empty_card())
            return

        if self._view == "week":
            self._view_layout.addWidget(self._week_card(week))
        else:
            self._view_layout.addWidget(self._day_card(week))

    def _empty_card(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "Your schedule is empty",
                "Add the lessons, study periods, practices and clubs that repeat each "
                "week. Pulse uses them to show what is coming up and to find the free "
                "time between them.",
                theme=self.theme,
                icon_name="calendar-clock",
                action_text="Add your first commitment",
                on_action=lambda: self.open_entry_dialog(),
                parent=self,
            )
        )
        return card

    def _week_card(self, week) -> QWidget:
        card = Card(
            "Week view",
            "Click a commitment to edit it, or an empty slot to add one",
            theme=self.theme,
            icon_name="calendar-days",
            parent=self,
        )
        header = WeekHeader(self.theme, parent=self)
        header.set_week(week, today=today())
        card.add_widget(header)

        calendar = WeekCalendar(self.theme, parent=self)
        calendar.set_week(
            week,
            today_weekday=today().weekday() if week.start <= today() <= week.end else None,
        )
        calendar.entry_selected.connect(self._edit)
        calendar.slot_selected.connect(self._add_at)
        card.add_widget(calendar)
        return card

    def _day_card(self, week) -> QWidget:
        day = week.day_for(self._selected_day)
        actual = week.start + timedelta(days=self._selected_day)
        card = Card(
            day_name(self._selected_day),
            format_full_date(actual),
            theme=self.theme,
            icon_name="calendar-clock",
            parent=self,
        )
        add_here = QPushButton("Add to this day", self)
        add_here.setObjectName("LinkButton")
        add_here.setCursor(Qt.CursorShape.PointingHandCursor)
        add_here.clicked.connect(
            lambda: self.open_entry_dialog(day_of_week=self._selected_day)
        )
        card.set_action(add_here)

        if day.is_empty:
            card.add_widget(
                EmptyState(
                    f"Nothing on {day_name(self._selected_day)}",
                    "This day has no commitments. Add one, or pick another day above.",
                    theme=self.theme,
                    icon_name="calendar-clock",
                    compact=True,
                    parent=self,
                )
            )
            return card

        timeline = DayTimeline(self.theme, parent=self)
        gaps = self._services.schedule.free_gaps(self._selected_day)
        timeline.set_day(day, gaps=gaps)
        timeline.entry_selected.connect(self._edit)
        card.add_widget(timeline)

        if gaps:
            total_free = sum(gap.minutes for gap in gaps)
            card.add_widget(
                caption(
                    f"{format_duration(total_free)} free between commitments on this day.",
                    parent=self,
                    wrap=True,
                )
            )
        return card

    # ----------------------------------------------------------------- views

    def _on_view(self, view: str) -> None:
        self._view = view
        self.reload()

    def _on_day(self, value: str) -> None:
        self._selected_day = int(value)
        self.reload()

    def _shift_week(self, direction: int) -> None:
        self._reference = self._reference + timedelta(days=7 * direction)
        self.reload()

    def _reset_week(self) -> None:
        self._reference = today()
        self.reload()

    # ----------------------------------------------------------------- edits

    def open_entry_dialog(
        self,
        *,
        day_of_week: int | None = None,
        start_at: time | None = None,
    ) -> None:
        dialog = ScheduleDialog(
            self.theme,
            day_of_week=day_of_week if day_of_week is not None else self._selected_day,
            start_at=start_at,
            parent=self.window(),
        )
        if dialog.exec():
            self._save(dialog.result_entry())
        dialog.deleteLater()

    def _add_at(self, day_of_week: int, start_at: object) -> None:
        if isinstance(start_at, time):
            self.open_entry_dialog(day_of_week=day_of_week, start_at=start_at)

    def _edit(self, entry_id: int) -> None:
        entry = self._services.data.schedule.get(entry_id)
        if entry is None:
            return
        dialog = ScheduleDialog(self.theme, entry=entry, parent=self.window())
        delete = QPushButton("Delete", dialog)
        delete.setObjectName("GhostButton")
        delete.setCursor(Qt.CursorShape.PointingHandCursor)
        delete.clicked.connect(lambda: self._delete_from(dialog, entry))
        dialog.body.addWidget(delete, 0, Qt.AlignmentFlag.AlignLeft)

        if dialog.exec():
            self._save(dialog.result_entry(), updating=True)
        dialog.deleteLater()

    def _delete_from(self, dialog, entry: SchoolScheduleEntry) -> None:
        if not confirm(
            self.theme,
            title="Remove this commitment?",
            question=(
                f'"{entry.title}" on {day_name(entry.day_of_week)} at '
                f"{entry.time_range} will be removed from every week. "
                "This cannot be undone."
            ),
            confirm_text="Remove",
            parent=self.window(),
        ):
            return
        if entry.id is not None and self._services.schedule.delete(entry.id):
            dialog.reject()
            self.reload()
            self.data_changed.emit()

    def _save(self, entry: SchoolScheduleEntry, *, updating: bool = False) -> None:
        try:
            if updating:
                self._services.schedule.update(entry)
            else:
                saved = self._services.schedule.add(entry)
                entry = saved
        except PulseError as exc:
            logger.exception("Could not save the schedule entry")
            self._show_save_error(exc)
            return

        clashes = self._services.schedule.clashes_with(entry)
        self.reload()
        self.data_changed.emit()
        if clashes:
            names = ", ".join(other.title for other in clashes[:3])
            logger.info("Saved entry clashes with: %s", names)
            self._notify_clash(entry, names)

    def _notify_clash(self, entry: SchoolScheduleEntry, names: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(
            self.window(),
            "Saved, and it overlaps",
            f'"{entry.title}" overlaps with {names}. It has been saved - the '
            "calendar draws overlapping commitments side by side.",
        )

    def _show_save_error(self, error: PulseError) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning(
            self.window(),
            "Pulse could not save that commitment",
            f"{error}\n\nYour other records have not been changed.",
        )


__all__ = ["SchedulePage"]
