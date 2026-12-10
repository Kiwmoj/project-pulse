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
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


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

        text = vbox(spacing=5)
        text.addWidget(styled_label(activity.title, "FeedTitle", parent=self))

        meta = hbox(spacing=8)
        meta.addWidget(CategoryChip(info.label, info.color_role, theme, parent=self))
        if show_date:
            meta.addWidget(
                styled_label(format_relative_date(activity.occurred_on), "FeedMeta", parent=self)
            )
        meta.addWidget(
            styled_label(f"{activity.intensity.title()} intensity", "FeedMeta", parent=self)
        )
        meta.addStretch(1)
        text.addLayout(meta)

        if activity.notes:
            text.addWidget(styled_label(activity.notes, "FeedNote", parent=self, wrap=True))
        layout.addLayout(text, 1)

        stats = hbox(spacing=18)
        stats.addWidget(
            ActivityStat(format_duration(activity.duration_minutes), "Duration", parent=self)
        )
        if activity.distance_km:
            stats.addWidget(ActivityStat(f"{activity.distance_km:g} km", "Distance", parent=self))
            pace = activity.pace_minutes_per_km
            if pace is not None:
                stats.addWidget(ActivityStat(_pace_label(pace), "Pace", parent=self))
        layout.addLayout(stats)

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
