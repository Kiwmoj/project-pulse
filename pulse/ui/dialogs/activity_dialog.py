"""Record or edit one activity."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QWidget,
)

from pulse.core.datetime_utils import today
from pulse.data.models import Activity
from pulse.services.catalog import (
    ACTIVITY_TYPE_CHOICES,
    INTENSITY_CHOICES,
    activity_type,
)
from pulse.services.recommendation_service import Suggestion
from pulse.services.training_service import PlanStart
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.layout_helpers import hbox
from pulse.ui.widgets.segmented import SegmentedControl

_MAX_TITLE = 80
_MAX_NOTES = 500


class ActivityDialog(PulseDialog):
    """The form behind "Record activity".

    The distance and incline boxes are only enabled for activity types that
    can have them, so a strength session can never be saved carrying
    kilometres and a walk outdoors can never be saved carrying a gradient.

    A session started from a training plan comes through this same form rather
    than a second one of its own: it arrives pre-filled from the plan, and the
    plan's id travels with it so the saved record can be traced back.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        activity: Activity | None = None,
        suggestion: Suggestion | None = None,
        plan: PlanStart | None = None,
        activity_type: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = activity is not None
        super().__init__(
            theme,
            title=_dialog_title(editing, plan),
            subtitle=_dialog_subtitle(editing, plan),
            submit_text="Save changes" if editing else "Record activity",
            width=480,
            parent=parent,
        )
        self._editing = activity
        # Editing keeps whatever link the record already had; a new session
        # started from a plan gains that plan's.
        self._workout_id = activity.workout_id if activity else (plan.workout_id if plan else None)

        # ------------------------------------------------------------- title
        self._title = QLineEdit(self)
        self._title.setMaxLength(_MAX_TITLE)
        self._title.setPlaceholderText("Morning run")
        self._title_field = FormField(
            "What did you do?",
            self._title,
            validator=lambda: None if self._title.text().strip() else "Give the activity a name.",
            parent=self,
        )
        self.body.addWidget(self._title_field)

        # -------------------------------------------------------- type + date
        self._type = QComboBox(self)
        for label, key in ACTIVITY_TYPE_CHOICES:
            self._type.addItem(label, key)
        self._type.currentIndexChanged.connect(self._sync_distance)

        self._date = QDateEdit(self)
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("d MMM yyyy")
        self._date.setMaximumDate(QDate.currentDate())
        self._date.setDate(QDate.currentDate())

        row = hbox(spacing=12)
        row.addWidget(FormField("Type", self._type, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        self._date_field = FormField(
            "Date",
            self._date,
            validator=self._check_date,
            parent=self,
        )
        row.addWidget(self._date_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        # --------------------------------------------------- duration + distance
        self._duration = QSpinBox(self)
        self._duration.setRange(0, 1440)
        self._duration.setSuffix(" min")
        self._duration.setValue(30)

        self._distance = QDoubleSpinBox(self)
        self._distance.setRange(0.0, 1000.0)
        self._distance.setDecimals(2)
        self._distance.setSingleStep(0.5)
        self._distance.setSuffix(" km")

        self._incline = QDoubleSpinBox(self)
        self._incline.setRange(0.0, 40.0)
        self._incline.setDecimals(1)
        self._incline.setSingleStep(0.5)
        self._incline.setSuffix(" %")

        measures = hbox(spacing=12)
        self._duration_field = FormField(
            "Duration",
            self._duration,
            validator=lambda: None
            if self._duration.value() > 0
            else "An activity needs a duration of at least one minute.",
            parent=self,
        )
        measures.addWidget(self._duration_field, 1, Qt.AlignmentFlag.AlignTop)
        self._distance_field = FormField(
            "Distance",
            self._distance,
            hint="Left blank unless you measured it",
            parent=self,
        )
        measures.addWidget(self._distance_field, 1, Qt.AlignmentFlag.AlignTop)
        self._incline_field = FormField(
            "Incline",
            self._incline,
            hint="As the machine reported it",
            parent=self,
        )
        measures.addWidget(self._incline_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(measures)

        # --------------------------------------------------------- intensity
        self._intensity = SegmentedControl(INTENSITY_CHOICES, current="moderate", parent=self)
        self.body.addWidget(FormField("Intensity", self._intensity, parent=self))

        # ------------------------------------------------------------- notes
        self._notes = QPlainTextEdit(self)
        self._notes.setPlaceholderText("How did it go? (optional)")
        self._notes.setFixedHeight(72)
        self.body.addWidget(
            FormField(
                "Notes",
                self._notes,
                hint=f"Up to {_MAX_NOTES} characters",
                validator=lambda: None
                if len(self._notes.toPlainText()) <= _MAX_NOTES
                else f"Notes are limited to {_MAX_NOTES} characters.",
                parent=self,
            )
        )

        if activity is not None:
            self._load(activity)
        elif plan is not None:
            self._load_plan(plan)
        elif suggestion is not None:
            self._load_suggestion(suggestion)
        elif activity_type is not None:
            # Opened from a section that is about one kind of session, so the
            # form starts on that kind. It is still a choice, not a lock.
            index = self._type.findData(activity_type)
            if index >= 0:
                self._type.setCurrentIndex(index)
        self._sync_distance()
        self._title.setFocus(Qt.FocusReason.OtherFocusReason)

    # -------------------------------------------------------------- loading

    def _load(self, activity: Activity) -> None:
        self._title.setText(activity.title)
        index = self._type.findData(activity.activity_type)
        if index >= 0:
            self._type.setCurrentIndex(index)
        self._date.setDate(QDate(activity.occurred_on))
        self._duration.setValue(activity.duration_minutes)
        self._distance.setValue(activity.distance_km or 0.0)
        self._incline.setValue(activity.incline_percent or 0.0)
        self._intensity.set_current(activity.intensity)
        self._notes.setPlainText(activity.notes or "")

    def _load_plan(self, plan: PlanStart) -> None:
        """Pre-fill from a training plan, leaving the student to confirm it.

        Every value is still editable: the plan's target is what it aims at,
        not what the session was, so the student records what they actually
        did before saving.
        """
        self._title.setText(plan.title)
        index = self._type.findData(plan.activity_type)
        if index >= 0:
            self._type.setCurrentIndex(index)
        self._duration.setValue(plan.minutes)
        if plan.notes:
            self._notes.setPlainText(plan.notes)

    def _load_suggestion(self, suggestion: Suggestion) -> None:
        """Pre-fill from a recommendation, leaving the student to confirm it."""
        self._title.setText(suggestion.title)
        index = self._type.findData(suggestion.activity_type)
        if index >= 0:
            self._type.setCurrentIndex(index)
        self._duration.setValue(suggestion.minutes)

    # ------------------------------------------------------------ behaviour

    def _sync_distance(self) -> None:
        """Only offer distance and incline where the type can have them."""
        info = activity_type(self._type.currentData())
        self._distance.setEnabled(info.supports_distance)
        self._distance_field.setVisible(info.supports_distance)
        if not info.supports_distance:
            self._distance.setValue(0.0)

        self._incline.setEnabled(info.supports_incline)
        self._incline_field.setVisible(info.supports_incline)
        if not info.supports_incline:
            self._incline.setValue(0.0)

    def _check_date(self) -> str | None:
        chosen = self._date.date().toPython()
        if chosen > today():
            return "An activity cannot be recorded in the future."
        return None

    def validate(self) -> list[str]:
        self.clear_message()
        problems = [
            problem
            for problem in (
                self._title_field.validate(),
                self._date_field.validate(),
                self._duration_field.validate(),
            )
            if problem
        ]
        return problems

    # --------------------------------------------------------------- result

    def result_activity(self) -> Activity:
        """The activity the form describes, validated by the model."""
        info = activity_type(self._type.currentData())
        distance = self._distance.value() if info.supports_distance else 0.0
        incline = self._incline.value() if info.supports_incline else 0.0
        notes = self._notes.toPlainText().strip()
        occurred: date = self._date.date().toPython()
        return Activity(
            id=self._editing.id if self._editing else None,
            title=self._title.text().strip(),
            activity_type=info.key,
            occurred_on=occurred,
            duration_minutes=self._duration.value(),
            distance_km=distance or None,
            incline_percent=incline or None,
            intensity=self._intensity.current,
            notes=notes or None,
            workout_id=self._workout_id,
        )


def _dialog_title(editing: bool, plan: PlanStart | None) -> str:
    if editing:
        return "Edit activity"
    return "Start this plan" if plan is not None else "Record activity"


def _dialog_subtitle(editing: bool, plan: PlanStart | None) -> str:
    if editing:
        return "Change what you recorded."
    if plan is not None:
        return (
            f'"{plan.title}" is filled in from the plan. Adjust it to what you '
            "actually did, then record it."
        )
    return "Everything here is stored on this device."
