"""Add or edit one weekly timetable commitment."""

from __future__ import annotations

from datetime import time

from PySide6.QtCore import QTime, Qt
from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QTimeEdit, QWidget

from pulse.core.datetime_utils import DAY_NAMES
from pulse.data.models import SchoolScheduleEntry
from pulse.services.catalog import SCHEDULE_CATEGORY_CHOICES
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.layout_helpers import hbox

_MAX_TITLE = 80
_MAX_NOTES = 500


class ScheduleDialog(PulseDialog):
    """The form behind "Add commitment" on My Schedule.

    A clash with an existing entry is reported but not blocked: timetables do
    genuinely overlap, and the calendar draws clashing entries side by side.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        entry: SchoolScheduleEntry | None = None,
        day_of_week: int | None = None,
        start_at: time | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = entry is not None
        super().__init__(
            theme,
            title="Edit commitment" if editing else "Add to your schedule",
            subtitle="This repeats every week on the day you choose.",
            submit_text="Save changes" if editing else "Add commitment",
            width=480,
            parent=parent,
        )
        self._editing = entry

        # ------------------------------------------------------------- title
        self._title = QLineEdit(self)
        self._title.setMaxLength(_MAX_TITLE)
        self._title.setPlaceholderText("Biology")
        self._title_field = FormField(
            "Commitment",
            self._title,
            validator=lambda: None if self._title.text().strip() else "Give it a name.",
            parent=self,
        )
        self.body.addWidget(self._title_field)

        # -------------------------------------------------------- category/day
        self._category = QComboBox(self)
        for label, key in SCHEDULE_CATEGORY_CHOICES:
            self._category.addItem(label, key)

        self._day = QComboBox(self)
        for index, name in enumerate(DAY_NAMES):
            self._day.addItem(name, index)

        row = hbox(spacing=12)
        row.addWidget(FormField("Category", self._category, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        row.addWidget(FormField("Day", self._day, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        # ------------------------------------------------------------- times
        self._start = QTimeEdit(self)
        self._end = QTimeEdit(self)
        for editor in (self._start, self._end):
            editor.setDisplayFormat("HH:mm")
        self._start.setTime(QTime(9, 0))
        self._end.setTime(QTime(10, 0))
        self._start.timeChanged.connect(self._follow_start)

        times = hbox(spacing=12)
        times.addWidget(FormField("Starts", self._start, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        self._end_field = FormField(
            "Ends",
            self._end,
            validator=lambda: None
            if self._end.time() > self._start.time()
            else "The end time has to be after the start time.",
            parent=self,
        )
        times.addWidget(self._end_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(times)

        # ------------------------------------------------------ subject/place
        self._subject = QLineEdit(self)
        self._subject.setMaxLength(60)
        self._subject.setPlaceholderText("Optional")
        self._location = QLineEdit(self)
        self._location.setMaxLength(80)
        self._location.setPlaceholderText("Optional")

        details = hbox(spacing=12)
        details.addWidget(FormField("Subject", self._subject, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        details.addWidget(FormField("Location", self._location, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(details)

        # ------------------------------------------------------------- notes
        self._notes = QPlainTextEdit(self)
        self._notes.setFixedHeight(64)
        self._notes.setPlaceholderText("Anything worth remembering (optional)")
        self.body.addWidget(
            FormField(
                "Notes",
                self._notes,
                validator=lambda: None
                if len(self._notes.toPlainText()) <= _MAX_NOTES
                else f"Notes are limited to {_MAX_NOTES} characters.",
                parent=self,
            )
        )

        if entry is not None:
            self._load(entry)
        else:
            if day_of_week is not None:
                self._day.setCurrentIndex(day_of_week % 7)
            if start_at is not None:
                self._start.setTime(QTime(start_at.hour, start_at.minute))
                self._follow_start(self._start.time())
        self._title.setFocus(Qt.FocusReason.OtherFocusReason)

    # -------------------------------------------------------------- loading

    def _load(self, entry: SchoolScheduleEntry) -> None:
        self._title.setText(entry.title)
        index = self._category.findData(entry.category)
        if index >= 0:
            self._category.setCurrentIndex(index)
        self._day.setCurrentIndex(entry.day_of_week)
        self._start.setTime(QTime(entry.start_time.hour, entry.start_time.minute))
        self._end.setTime(QTime(entry.end_time.hour, entry.end_time.minute))
        self._subject.setText(entry.subject or "")
        self._location.setText(entry.location or "")
        self._notes.setPlainText(entry.notes or "")

    def _follow_start(self, value: QTime) -> None:
        """Keep the end time an hour after the start while it trails it."""
        if self._end.time() <= value:
            self._end.setTime(value.addSecs(3600))

    # ------------------------------------------------------------ behaviour

    def validate(self) -> list[str]:
        self.clear_message()
        return [
            problem
            for problem in (self._title_field.validate(), self._end_field.validate())
            if problem
        ]

    # --------------------------------------------------------------- result

    def result_entry(self) -> SchoolScheduleEntry:
        """The commitment the form describes, validated by the model."""
        return SchoolScheduleEntry(
            id=self._editing.id if self._editing else None,
            title=self._title.text().strip(),
            category=self._category.currentData(),
            day_of_week=int(self._day.currentData()),
            start_time=self._start.time().toPython(),
            end_time=self._end.time().toPython(),
            subject=self._subject.text().strip() or None,
            location=self._location.text().strip() or None,
            notes=self._notes.toPlainText().strip() or None,
        )
