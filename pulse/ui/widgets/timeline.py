"""The day timeline: one day's commitments as an agenda.

Used on the Command Center for today, and on My Schedule for whichever day is
selected. Free time between commitments is drawn as its own row, because an
unbooked hour is information - it is what the scheduling engine builds its
suggestions from.
"""

from __future__ import annotations

from datetime import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QSizePolicy, QWidget

from pulse.core.datetime_utils import format_duration, format_time
from pulse.data.models import SchoolScheduleEntry
from pulse.services.catalog import schedule_category
from pulse.services.schedule_service import DaySchedule, FreeGap
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.chip import CategoryChip
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, sync_height_for_width, vbox

#: Width of the time gutter, wide enough for "09:00".
_TIME_COLUMN = 52
#: Width of the coloured spine beside each entry.
_SPINE_WIDTH = 3


class _Spine(QFrame):
    """The vertical colour bar marking an entry's category."""

    def __init__(
        self,
        color_role: str,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._role = color_role
        self.setFixedWidth(_SPINE_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        theme.theme_changed.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self._theme.color_for_role(self._role)))
        radius = _SPINE_WIDTH / 2
        painter.drawRoundedRect(self.rect(), radius, radius)
        painter.end()


class TimelineEntry(QFrame):
    """One commitment in the agenda."""

    clicked = Signal(int)

    def __init__(
        self,
        entry: SchoolScheduleEntry,
        theme: ThemeManager,
        *,
        is_now: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("ListRow")
        info = schedule_category(entry.category)

        layout = hbox(self, margins=(10, 9, 12, 9), spacing=11)

        times = vbox(spacing=1)
        times.addWidget(styled_label(format_time(entry.start_time), "TimelineTime", parent=self))
        times.addWidget(styled_label(format_time(entry.end_time), "TimelineRange", parent=self))
        holder = QFrame(self)
        holder.setFixedWidth(_TIME_COLUMN)
        holder.setLayout(times)
        layout.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)

        layout.addWidget(_Spine(info.color_role, theme, parent=self))

        text = vbox(spacing=4)
        title_row = hbox(spacing=8)
        title_row.addWidget(styled_label(entry.title, "RowTitle", parent=self))
        if is_now:
            title_row.addWidget(
                styled_label("NOW", "SuggestionWindow", parent=self)
            )
        title_row.addStretch(1)
        text.addLayout(title_row)

        detail = hbox(spacing=8)
        detail.addWidget(CategoryChip(info.label, info.color_role, theme, parent=self))
        parts = [part for part in (entry.subject, entry.location) if part]
        if parts:
            detail.addWidget(styled_label(" - ".join(parts), "RowMeta", parent=self))
        detail.addWidget(
            styled_label(format_duration(entry.duration_minutes), "RowMeta", parent=self)
        )
        detail.addStretch(1)
        text.addLayout(detail)
        layout.addLayout(text, 1)

        sync_height_for_width(self)

    def mouseReleaseEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        if self.entry.id is not None:
            self.clicked.emit(self.entry.id)
        super().mouseReleaseEvent(event)


class TimelineGap(QFrame):
    """A stretch of unbooked time between two commitments."""

    def __init__(self, gap: FreeGap, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TimelineGap")
        layout = hbox(self, margins=(10, 7, 12, 7), spacing=11)

        holder = QFrame(self)
        holder.setFixedWidth(_TIME_COLUMN)
        holder_layout = vbox(holder, margins=0, spacing=0)
        holder_layout.addWidget(styled_label(format_time(gap.start), "TimelineRange", parent=self))
        layout.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)

        layout.addWidget(
            styled_label(
                f"{format_duration(gap.minutes)} free {gap.describe()}",
                "TimelineGapText",
                parent=self,
                wrap=True,
            ),
            1,
        )
        sync_height_for_width(self)


class DayTimeline(QFrame):
    """A day's commitments and the free time between them."""

    entry_selected = Signal(int)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._layout = vbox(self, margins=0, spacing=6)

    def set_day(
        self,
        day: DaySchedule,
        *,
        now: time | None = None,
        gaps: list[FreeGap] | None = None,
        limit: int | None = None,
    ) -> int:
        """Rebuild the agenda. Returns how many commitments were shown."""
        clear_layout(self._layout)

        entries = [item.entry for item in day.entries]
        if now is not None:
            entries = [entry for entry in entries if entry.end_time > now] or entries
        if limit is not None:
            entries = entries[:limit]

        by_start = {gap.start: gap for gap in (gaps or [])}
        shown = 0
        for entry in entries:
            is_now = now is not None and entry.start_time <= now < entry.end_time
            row = TimelineEntry(entry, self._theme, is_now=is_now, parent=self)
            row.clicked.connect(self.entry_selected.emit)
            self._layout.addWidget(row)
            shown += 1

            gap = by_start.get(entry.end_time)
            if gap is not None:
                self._layout.addWidget(TimelineGap(gap, parent=self))

        sync_height_for_width(self)
        return shown
