"""The activity row: one recorded session, shown the same way everywhere.

The Command Center's "recent activity" list and the Activity feed show the
same records, so they share this widget. A field that was never recorded is
left out rather than shown as a zero - an activity with no distance simply has
no distance on it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.core.datetime_utils import format_duration, format_relative_date
from pulse.data.models import Activity
from pulse.services.catalog import activity_type
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.chip import CategoryChip
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


#: The narrowest the title and note column is still worth reading at.
_TEXT_FLOOR: int = 230


class ActivityStat(QFrame):
    """A value with its label, used along the right of an activity row."""

    def __init__(self, value: str, label: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = vbox(self, margins=0, spacing=1)
        layout.addWidget(
            styled_label(value, "FeedStatValue", parent=self, alignment=Qt.AlignmentFlag.AlignRight)
        )
        layout.addWidget(
            styled_label(label, "FeedStatLabel", parent=self, alignment=Qt.AlignmentFlag.AlignRight)
        )


class ActivityRow(QFrame):
    """One recorded activity."""

    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(
        self,
        activity: Activity,
        theme: ThemeManager,
        *,
        show_date: bool = True,
        show_actions: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.activity = activity
        self._theme = theme
        self.setObjectName("FeedRow")

        info = activity_type(activity.activity_type)
        padding = theme.metrics.card_padding - 4
        layout = hbox(self, margins=(padding, padding - 2, padding, padding - 2), spacing=13)

        layout.addWidget(
            IconTile(info.icon, theme, role=info.color_role, parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        # The title wraps and the meta and figures flow, so a long title or a
        # row with distance and pace on it reflows on a narrow window instead
        # of pushing the page wider than it can scroll.
        words = QWidget(self)
        # A wrapping label asks for very little width, so without a floor the
        # figures beside it would squeeze the title and note into a column a
        # few words wide. This is the narrowest the text is still readable at.
        words.setMinimumWidth(_TEXT_FLOOR)
        text = vbox(words, margins=0, spacing=5)
        text.addWidget(styled_label(activity.title, "FeedTitle", parent=self, wrap=True))

        meta = FlowRow(horizontal_spacing=8, vertical_spacing=5, parent=self)
        meta.add_widget(CategoryChip(info.label, info.color_role, theme, parent=self))
        if show_date:
            meta.add_widget(
                styled_label(format_relative_date(activity.occurred_on), "FeedMeta", parent=self)
            )
        meta.add_widget(
            styled_label(f"{activity.intensity.title()} intensity", "FeedMeta", parent=self)
        )
        text.addWidget(meta)

        if activity.notes:
            text.addWidget(styled_label(activity.notes, "FeedNote", parent=self, wrap=True))
        layout.addWidget(words, 1)

        # The figures keep to one line wherever they fit, and wrap only once
        # the text beside them is down to its floor.
        stats = FlowRow(horizontal_spacing=18, vertical_spacing=5, parent=self)
        stats.yield_width_to_neighbours()
        stats.add_widget(
            ActivityStat(format_duration(activity.duration_minutes), "Duration", parent=self)
        )
        if activity.distance_km:
            stats.add_widget(ActivityStat(f"{activity.distance_km:g} km", "Distance", parent=self))
            # A treadmill reports speed and gradient, so that is what its
            # sessions show; everything else keeps the pace a runner reads.
            if activity.supports_incline:
                speed = activity.average_speed_kmh
                if speed is not None:
                    stats.add_widget(ActivityStat(f"{speed:.1f} km/h", "Speed", parent=self))
            else:
                pace = activity.pace_minutes_per_km
                if pace is not None:
                    stats.add_widget(ActivityStat(_pace_label(pace), "Pace", parent=self))
        if activity.incline_percent:
            stats.add_widget(ActivityStat(f"{activity.incline_percent:g}%", "Incline", parent=self))
        layout.addWidget(stats, 0, Qt.AlignmentFlag.AlignTop)

        if show_actions and activity.id is not None:
            actions = hbox(spacing=2)
            edit = IconButton("edit", theme, tooltip="Edit this activity", parent=self)
            edit.clicked.connect(lambda: self.edit_requested.emit(activity.id))
            remove = IconButton(
                "trash", theme, tooltip="Delete this activity", danger=True, parent=self
            )
            remove.clicked.connect(lambda: self.delete_requested.emit(activity.id))
            actions.addWidget(edit)
            actions.addWidget(remove)
            layout.addLayout(actions)

        sync_height_for_width(self)


def _pace_label(minutes_per_km: float) -> str:
    """``4:50 /km`` - the form every running app uses."""
    whole = int(minutes_per_km)
    seconds = round((minutes_per_km - whole) * 60)
    if seconds == 60:
        whole, seconds = whole + 1, 0
    return f"{whole}:{seconds:02d} /km"
