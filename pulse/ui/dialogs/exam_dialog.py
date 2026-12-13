"""Write down an examination, a test or a piece of work that falls due."""

from __future__ import annotations

from datetime import date, time

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QTimeEdit,
    QWidget,
)

from pulse.data.models import Assessment
from pulse.services.exam_service import KIND_CHOICES
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption
from pulse.ui.widgets.layout_helpers import hbox

_MAX_TITLE = 80
_MAX_NOTES = 500


class ExamDialog(PulseDialog):
    """The form behind "Add an exam", and behind editing one.

    Writing an exam down here adds a row of its own. It never edits the
    timetable, and the timetable is never rearranged around it.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        assessment: Assessment | None = None,
        subjects: list[str] | None = None,
        today: date | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = assessment is not None
        super().__init__(
            theme,
            title="Edit this" if editing else "Add an exam or deadline",
            subtitle=(
                "Change what you wrote down."
                if editing
                else "The day it falls on, and how much revision you want to "
                "put in. Both are yours to change."
            ),
            submit_text="Save" if editing else "Add it",
            width=480,
            parent=parent,
        )
        self._editing = assessment
        self._today = today or date.today()

        # ------------------------------------------------------------- title
        self._title = QLineEdit(self)
        self._title.setMaxLength(_MAX_TITLE)
        self._title.setPlaceholderText("Physics paper 2")
        self._title_field = FormField(
            "What is it",
            self._title,
            validator=lambda: None
            if self._title.text().strip()
            else "Give it a name.",
            parent=self,
        )
        self.body.addWidget(self._title_field)

        # ------------------------------------------------------ kind + subject
        self._kind = QComboBox(self)
        for label, key in KIND_CHOICES:
            self._kind.addItem(label, key)

        self._subject = QComboBox(self)
        self._subject.setEditable(True)
        self._subject.addItem("")
        for subject in subjects or []:
            self._subject.addItem(subject)
        self._subject.setCurrentText("")
        self._subject.lineEdit().setPlaceholderText("Physics")

        row = hbox(spacing=12)
        row.addWidget(FormField("Kind", self._kind, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        row.addWidget(
            FormField(
                "Subject",
                self._subject,
                hint="Study sessions with this subject count towards it",
                parent=self,
            ),
            1,
            Qt.AlignmentFlag.AlignTop,
        )
        self.body.addLayout(row)

        # -------------------------------------------------------------- date
        self._due = QDateEdit(self)
        self._due.setCalendarPopup(True)
        self._due.setDisplayFormat("d MMM yyyy")
        self._due.setDate(QDate(self._today.year, self._today.month, self._today.day))
        self.body.addWidget(FormField("Day", self._due, parent=self))

        # -------------------------------------------------------------- time
        self._timed = QCheckBox("It has a time", self)
        self._timed.toggled.connect(self._sync_time)
        self.body.addWidget(self._timed)

        self._start = QTimeEdit(self)
        self._start.setDisplayFormat("HH:mm")
        self._start.setTime(QTime(9, 0))
        self._end = QTimeEdit(self)
        self._end.setDisplayFormat("HH:mm")
        self._end.setTime(QTime(10, 30))
        times = hbox(spacing=12)
        self._start_field = FormField("Starts", self._start, parent=self)
        self._end_field = FormField("Ends", self._end, parent=self)
        times.addWidget(self._start_field, 1, Qt.AlignmentFlag.AlignTop)
        times.addWidget(self._end_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(times)
        self._sync_time(False)

        # ----------------------------------------------------------- revision
        self._target = QSpinBox(self)
        self._target.setRange(0, 10000)
        self._target.setSingleStep(30)
        self._target.setSuffix(" min")
        self._target.setSpecialValueText("No target")
        self.body.addWidget(
            FormField(
                "Revision you want to put in",
                self._target,
                hint="Your own target. Leave it at none and Pulse sets none.",
                parent=self,
            )
        )

        # -------------------------------------------------------------- notes
        self._location = QLineEdit(self)
        self._location.setMaxLength(80)
        self._location.setPlaceholderText("Sports hall")
        self.body.addWidget(FormField("Where", self._location, parent=self))

        self._notes = QPlainTextEdit(self)
        self._notes.setPlaceholderText("Topics, what to take, anything else (optional)")
        self._notes.setFixedHeight(66)
        self.body.addWidget(FormField("Notes", self._notes, parent=self))

        self.body.addWidget(
            caption(
                "Writing this down adds one entry. It does not change your "
                "timetable, and nothing you have already planned is moved.",
                parent=self,
                wrap=True,
            )
        )

        if assessment is not None:
            self._load(assessment)
        self._title.setFocus()

    # ------------------------------------------------------------- behaviour

    def _sync_time(self, checked: bool) -> None:
        self._start_field.setVisible(checked)
        self._end_field.setVisible(checked)

    def _load(self, assessment: Assessment) -> None:
        self._title.setText(assessment.title)
        index = self._kind.findData(assessment.kind)
        if index >= 0:
            self._kind.setCurrentIndex(index)
        self._subject.setCurrentText(assessment.subject or "")
        self._due.setDate(
            QDate(assessment.due_on.year, assessment.due_on.month, assessment.due_on.day)
        )
        self._timed.setChecked(assessment.start_time is not None)
        if assessment.start_time:
            self._start.setTime(
                QTime(assessment.start_time.hour, assessment.start_time.minute)
            )
        if assessment.end_time:
            self._end.setTime(QTime(assessment.end_time.hour, assessment.end_time.minute))
        self._target.setValue(assessment.revision_target_minutes)
        self._location.setText(assessment.location or "")
        self._notes.setPlainText(assessment.notes or "")

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        self.clear_message()
        problems = []
        problem = self._title_field.validate()
        if problem:
            problems.append(problem)
        if self._timed.isChecked():
            start = self._start.time()
            end = self._end.time()
            if end <= start:
                problems.append("The end time has to be after the start time.")
        return problems

    # --------------------------------------------------------------- result

    def result_assessment(self) -> Assessment:
        picked = self._due.date()
        start = end = None
        if self._timed.isChecked():
            start = time(self._start.time().hour(), self._start.time().minute())
            end = time(self._end.time().hour(), self._end.time().minute())
        return Assessment(
            id=self._editing.id if self._editing else None,
            title=self._title.text().strip(),
            subject=self._subject.currentText().strip() or None,
            kind=self._kind.currentData(),
            due_on=date(picked.year(), picked.month(), picked.day()),
            start_time=start,
            end_time=end,
            location=self._location.text().strip() or None,
            notes=self._notes.toPlainText().strip()[:_MAX_NOTES] or None,
            revision_target_minutes=self._target.value(),
            is_done=self._editing.is_done if self._editing else False,
        )


__all__ = ["ExamDialog"]
