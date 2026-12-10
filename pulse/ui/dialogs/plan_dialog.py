"""Build or edit one training plan, together with the exercises in it."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from pulse.data.models import Workout, WorkoutExercise
from pulse.services.catalog import WORKOUT_FOCUS_CHOICES, workout_focus
from pulse.services.training_service import TrainingPlan
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.exercise_dialog import ExerciseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.exercise_row import ExerciseRow
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox

_MAX_NAME = 80
_MAX_DESCRIPTION = 1000

#: The exercise list scrolls past this height rather than pushing the dialog
#: off the screen. A plan may hold as many exercises as the student wants.
_LIST_MAX_HEIGHT = 230


class PlanDialog(PulseDialog):
    """The form behind "Create plan".

    The plan's header and its exercise list are edited together and saved
    together, because a plan whose exercises were written separately could be
    left half-updated if the second write failed.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        plan: TrainingPlan | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = plan is not None
        super().__init__(
            theme,
            title="Edit plan" if editing else "Create a plan",
            subtitle=(
                "Change the plan, or the exercises in it."
                if editing
                else "A reusable plan you can start whenever it suits your week."
            ),
            submit_text="Save plan" if editing else "Create plan",
            width=540,
            parent=parent,
        )
        self._theme = theme
        self._editing = plan
        self._exercises: list[WorkoutExercise] = list(plan.exercises) if plan else []

        # -------------------------------------------------------------- name
        self._name = QLineEdit(self)
        self._name.setMaxLength(_MAX_NAME)
        self._name.setPlaceholderText("Full body base")
        self._name_field = FormField(
            "Plan name",
            self._name,
            validator=lambda: None if self._name.text().strip() else "Give the plan a name.",
            parent=self,
        )
        self.body.addWidget(self._name_field)

        # ------------------------------------------------------ focus + length
        self._focus = QComboBox(self)
        for label, key in WORKOUT_FOCUS_CHOICES:
            self._focus.addItem(label, key)
        self._focus.currentIndexChanged.connect(self._sync_focus_hint)

        self._minutes = QSpinBox(self)
        self._minutes.setRange(1, 600)
        self._minutes.setSuffix(" min")
        self._minutes.setValue(30)

        row = hbox(spacing=12)
        self._focus_field = FormField(
            "Type",
            self._focus,
            hint="",
            parent=self,
        )
        row.addWidget(self._focus_field, 1, Qt.AlignmentFlag.AlignTop)
        self._minutes_field = FormField(
            "Target duration",
            self._minutes,
            hint="What you aim to spend on it",
            validator=lambda: None
            if self._minutes.value() > 0
            else "A plan needs a target of at least one minute.",
            parent=self,
        )
        row.addWidget(self._minutes_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        # ------------------------------------------------------- description
        self._description = QPlainTextEdit(self)
        self._description.setPlaceholderText("What this plan is for, and how to run it.")
        self._description.setFixedHeight(66)
        self._description_field = FormField(
            "Description",
            self._description,
            hint=f"Optional, up to {_MAX_DESCRIPTION} characters",
            validator=lambda: None
            if len(self._description.toPlainText()) <= _MAX_DESCRIPTION
            else f"The description is limited to {_MAX_DESCRIPTION} characters.",
            parent=self,
        )
        self.body.addWidget(self._description_field)

        # --------------------------------------------------------- exercises
        self.body.addWidget(self._build_exercise_section())

        if plan is not None:
            self._load(plan)
        self._sync_focus_hint()
        self._render_exercises()
        self._name.setFocus(Qt.FocusReason.OtherFocusReason)

    # --------------------------------------------------------------- scaffold

    def _build_exercise_section(self) -> QWidget:
        host = QFrame(self)
        layout = vbox(host, margins=0, spacing=7)

        heading = hbox(spacing=8)
        heading.addWidget(styled_label("EXERCISES", "FieldLabel", parent=host))
        self._count_label = caption("", parent=host)
        heading.addWidget(self._count_label)
        heading.addStretch(1)
        add = QPushButton("Add exercise", host)
        add.setObjectName("LinkButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_exercise)
        heading.addWidget(add)
        layout.addLayout(heading)

        self._scroll = QScrollArea(host)
        self._scroll.setObjectName("ExerciseScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setMaximumHeight(_LIST_MAX_HEIGHT)

        self._list_host = QFrame(self._scroll)
        self._list_layout = vbox(self._list_host, margins=0, spacing=6)
        self._scroll.setWidget(self._list_host)
        layout.addWidget(self._scroll)
        return host

    # --------------------------------------------------------------- loading

    def _load(self, plan: TrainingPlan) -> None:
        self._name.setText(plan.name)
        index = self._focus.findData(plan.focus)
        if index >= 0:
            self._focus.setCurrentIndex(index)
        self._minutes.setValue(plan.planned_minutes)
        self._description.setPlainText(plan.description)

    def _sync_focus_hint(self) -> None:
        """Say, in words, what a session of this plan will be recorded as."""
        info = workout_focus(self._focus.currentData())
        self._focus_field.set_hint(f"Recorded as a {info.label.lower()} activity")

    # ------------------------------------------------------------- exercises

    @property
    def exercises(self) -> tuple[WorkoutExercise, ...]:
        """The exercise list as it currently stands in the form."""
        return tuple(self._exercises)

    def _render_exercises(self) -> None:
        clear_layout(self._list_layout)
        total = len(self._exercises)
        self._count_label.setText("None yet" if not total else f"{total} in order")

        if not total:
            self._list_layout.addWidget(
                caption(
                    "A plan can be saved with no exercises - the name, type and "
                    "target are enough to start it.",
                    parent=self._list_host,
                    wrap=True,
                )
            )
            return

        for index, exercise in enumerate(self._exercises):
            row = ExerciseRow(
                exercise,
                self._theme,
                index=index,
                show_actions=True,
                can_move_up=index > 0,
                can_move_down=index < total - 1,
                parent=self._list_host,
            )
            row.edit_requested.connect(self._edit_exercise)
            row.delete_requested.connect(self._remove_exercise)
            row.move_requested.connect(self._move_exercise)
            self._list_layout.addWidget(row)

    def _add_exercise(self) -> None:
        dialog = ExerciseDialog(self._theme, parent=self)
        if dialog.exec():
            self._exercises.append(dialog.result_exercise())
            self._render_exercises()
        dialog.deleteLater()

    def _edit_exercise(self, index: int) -> None:
        if not 0 <= index < len(self._exercises):
            return
        dialog = ExerciseDialog(self._theme, exercise=self._exercises[index], parent=self)
        if dialog.exec():
            self._exercises[index] = dialog.result_exercise()
            self._render_exercises()
        dialog.deleteLater()

    def _remove_exercise(self, index: int) -> None:
        if not 0 <= index < len(self._exercises):
            return
        del self._exercises[index]
        self._render_exercises()

    def _move_exercise(self, index: int, direction: int) -> None:
        target = index + direction
        if not (0 <= index < len(self._exercises) and 0 <= target < len(self._exercises)):
            return
        self._exercises[index], self._exercises[target] = (
            self._exercises[target],
            self._exercises[index],
        )
        self._render_exercises()

    # ------------------------------------------------------------ validation

    def validate(self) -> list[str]:
        self.clear_message()
        return [
            problem
            for problem in (
                self._name_field.validate(),
                self._minutes_field.validate(),
                self._description_field.validate(),
            )
            if problem
        ]

    # --------------------------------------------------------------- results

    def result_workout(self) -> Workout:
        """The plan header the form describes, validated by the model."""
        description = self._description.toPlainText().strip()
        return Workout(
            id=self._editing.id if self._editing else None,
            name=self._name.text().strip(),
            focus=self._focus.currentData(),
            planned_minutes=self._minutes.value(),
            notes=description or None,
        )

    def result_exercises(self) -> tuple[WorkoutExercise, ...]:
        """The exercises in their current order, renumbered from zero."""
        return tuple(
            exercise.model_copy(update={"position": index})
            for index, exercise in enumerate(self._exercises)
        )


__all__ = ["PlanDialog"]
