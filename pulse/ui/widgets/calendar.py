"""The weekly calendar grid.

Commitments are real widgets positioned on a painted grid rather than one
custom-drawn picture, so each block has its own hover state, tooltip and click
target. Where entries clash, the columns worked out by
:func:`pulse.services.schedule_service.layout_day` are used to place them side
by side instead of on top of each other.
"""

from __future__ import annotations

from datetime import date, time

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QSizePolicy, QWidget

from pulse.core.datetime_utils import day_abbreviation, format_duration, format_time
from pulse.data.models import SchoolScheduleEntry
from pulse.services.catalog import schedule_category
from pulse.services.schedule_service import WeekSchedule
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox

#: Width of the hour gutter down the left.
GUTTER_WIDTH = 54
#: Pixels per minute. An hour is this times sixty.
MINUTE_HEIGHT = 1.05
#: No block is drawn shorter than this, so a 20-minute slot stays readable.
MIN_BLOCK_HEIGHT = 26
#: Horizontal breathing room inside a day column.
COLUMN_PADDING = 3
#: Room above the first hour line so its label is not cut off by the card.
TOP_INSET = 10
#: Tint strength for an event block.
_FILL_ALPHA = 46
_FILL_ALPHA_HOVER = 72


class EventBlock(QFrame):
    """One commitment drawn on the grid."""

    clicked = Signal(int)

    def __init__(
        self,
        entry: SchoolScheduleEntry,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry = entry
        self._theme = theme
        self._hovered = False
        self._info = schedule_category(entry.category)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(
            f"{entry.title}\n{entry.time_range}  ({format_duration(entry.duration_minutes)})"
            + (f"\n{entry.location}" if entry.location else "")
        )

        layout = vbox(self, margins=(7, 5, 6, 5), spacing=1)
        self._title = styled_label(entry.title, "RowTitle", parent=self)
        self._title.setWordWrap(False)
        layout.addWidget(self._title)
        self._time = styled_label(format_time(entry.start_time), "RowMeta", parent=self)
        layout.addWidget(self._time)
        layout.addStretch(1)

        theme.theme_changed.connect(self._restyle)
        self._restyle()

    def _restyle(self) -> None:
        hue = QColor(self._theme.color_for_role(self._info.color_role))
        fill = QColor(hue)
        fill.setAlpha(_FILL_ALPHA_HOVER if self._hovered else _FILL_ALPHA)
        radius = self._theme.metrics.radius_sm
        self.setStyleSheet(
            f"EventBlock {{ background-color: rgba({fill.red()},{fill.green()},{fill.blue()},"
            f"{fill.alphaF():.3f}); border-left: 3px solid {hue.name()}; "
            f"border-radius: {radius}px; }}"
        )

    def enterEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        self._hovered = True
        self._restyle()
        super().enterEvent(event)

    def leaveEvent(self, event: object) -> None:  # noqa: N802 - Qt naming
        self._hovered = False
        self._restyle()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        if event.button() == Qt.MouseButton.LeftButton and self.entry.id is not None:
            self.clicked.emit(self.entry.id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def show_compact(self, compact: bool) -> None:
        """Hide the time line when the block is too short to hold it."""
        self._time.setVisible(not compact)


class WeekCalendar(QWidget):
    """Seven day columns against an hour grid."""

    #: An existing commitment was clicked. Carries its id.
    entry_selected = Signal(int)
    #: An empty slot was clicked. Carries ``(day_of_week, time)``.
    slot_selected = Signal(int, object)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._week: WeekSchedule | None = None
        self._blocks: list[tuple[EventBlock, int, int]] = []
        self._window = (8 * 60, 17 * 60)
        self._today = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    # ------------------------------------------------------------------ data

    def set_week(self, week: WeekSchedule, *, today_weekday: int | None = None) -> None:
        """Rebuild the grid for ``week``."""
        for block, _day, _column in self._blocks:
            block.setParent(None)
            block.deleteLater()
        self._blocks = []

        self._week = week
        self._window = week.window
        self._today = today_weekday if today_weekday is not None else -1

        for day in week.days:
            for positioned in day.entries:
                block = EventBlock(positioned.entry, self._theme, parent=self)
                block.clicked.connect(self.entry_selected.emit)
                block.show()
                self._blocks.append((block, day.day_of_week, positioned.column))

        self.setFixedHeight(self._grid_height())
        self._place_blocks()
        self.update()

    # --------------------------------------------------------------- metrics

    def _grid_height(self) -> int:
        start, end = self._window
        return int((end - start) * MINUTE_HEIGHT) + TOP_INSET + 2

    def _column_width(self) -> float:
        return max(1.0, (self.width() - GUTTER_WIDTH) / 7)

    def _y_for(self, minute: int) -> float:
        return TOP_INSET + (minute - self._window[0]) * MINUTE_HEIGHT

    def _minute_at(self, y: float) -> int:
        return int(self._window[0] + max(0.0, y - TOP_INSET) / MINUTE_HEIGHT)

    def _day_at(self, x: float) -> int:
        if x < GUTTER_WIDTH:
            return -1
        return min(6, int((x - GUTTER_WIDTH) / self._column_width()))

    # --------------------------------------------------------------- layout

    def _place_blocks(self) -> None:
        week = self._week
        if week is None:
            return
        column_width = self._column_width()
        for block, day_index, column in self._blocks:
            positioned = next(
                item
                for item in week.day_for(day_index).entries
                if item.entry.id == block.entry.id and item.column == column
            )
            entry = positioned.entry
            share = column_width / positioned.column_count
            left = GUTTER_WIDTH + day_index * column_width + column * share
            top = self._y_for(entry.start_minute)
            height = max(
                MIN_BLOCK_HEIGHT,
                (entry.end_minute - entry.start_minute) * MINUTE_HEIGHT,
            )
            block.setGeometry(
                QRect(
                    int(left + COLUMN_PADDING),
                    int(top + 1),
                    int(share - COLUMN_PADDING * 2),
                    int(height - 2),
                )
            )
            block.show_compact(height < 42)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._place_blocks()

    # -------------------------------------------------------------- painting

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        colors = self._theme.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        font = QFont(self._theme.font_family)
        font.setPixelSize(self._theme.metrics.type_scale.micro)
        painter.setFont(font)

        column_width = self._column_width()
        start, end = self._window

        # today's column, behind everything else
        if 0 <= self._today <= 6:
            painter.fillRect(
                QRect(
                    int(GUTTER_WIDTH + self._today * column_width),
                    0,
                    int(column_width),
                    self.height(),
                ),
                QColor(colors.accent_soft),
            )

        # hour lines and their labels
        for minute in range(start, end + 1, 60):
            y = self._y_for(minute)
            painter.setPen(QColor(colors.chart_grid))
            painter.drawLine(GUTTER_WIDTH, int(y), self.width(), int(y))
            painter.setPen(QColor(colors.text_muted))
            painter.drawText(
                QRect(0, int(y) - 7, GUTTER_WIDTH - 10, 14),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{minute // 60:02d}:00",
            )

        # half-hour lines, fainter
        faint = QColor(colors.chart_grid)
        faint.setAlpha(110)
        painter.setPen(faint)
        for minute in range(start + 30, end, 60):
            y = self._y_for(minute)
            painter.drawLine(GUTTER_WIDTH, int(y), self.width(), int(y))

        # day separators
        painter.setPen(QColor(colors.divider))
        for index in range(8):
            x = int(GUTTER_WIDTH + index * column_width)
            painter.drawLine(x, 0, x, self.height())

        painter.end()

    # ----------------------------------------------------------- interaction

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt naming
        """Clicking empty grid offers to add a commitment there."""
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        position = event.position()
        day = self._day_at(position.x())
        if day < 0:
            return
        minute = self._minute_at(position.y())
        rounded = max(0, min(23 * 60 + 30, (minute // 30) * 30))
        self.slot_selected.emit(day, time(hour=rounded // 60, minute=rounded % 60))
        event.accept()


class WeekHeader(QFrame):
    """The day names above the grid, aligned to its columns."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CalendarHeader")
        self._theme = theme
        self._columns: list[tuple] = []

        layout = hbox(self, margins=(0, 8, 0, 8), spacing=0)
        gutter = QFrame(self)
        gutter.setFixedWidth(GUTTER_WIDTH)
        layout.addWidget(gutter)

        for index in range(7):
            column = QFrame(self)
            column_layout = vbox(column, margins=0, spacing=1)
            name = styled_label(
                day_abbreviation(index),
                "CalendarDayName",
                parent=column,
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
            day_label = styled_label(
                "",
                "CalendarDayDate",
                parent=column,
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
            column_layout.addWidget(name)
            column_layout.addWidget(day_label)
            layout.addWidget(column, 1)
            self._columns.append((name, day_label))

    def set_week(self, week: WeekSchedule, *, today: date | None = None) -> None:
        """Label each column with its date, marking today."""
        for index, (name, day_label) in enumerate(self._columns):
            day = week.days[index].day
            is_today = day is not None and day == today
            name.setObjectName("CalendarDayNameToday" if is_today else "CalendarDayName")
            day_label.setObjectName("CalendarDayDateToday" if is_today else "CalendarDayDate")
            count = week.days[index].count
            day_label.setText(
                f"{day.strftime('%d %b')}" if day else ""
            )
            name.setToolTip(f"{count} commitment{'' if count == 1 else 's'}")
            for widget in (name, day_label):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
