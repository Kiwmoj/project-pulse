"""Add or edit one exercise inside a training plan."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QSpinBox, QWidget

from pulse.data.models import WorkoutExercise
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.layout_helpers import hbox

_MAX_NAME = 80
_MAX_REPS = 30
_MAX_LOAD = 40
_MAX_NOTES = 300

#: ``0`` in these boxes means "not given", which is why they read as a special
#: value rather than as a measurement of zero sets or zero seconds of rest.
_UNSET = 0


class ExerciseDialog(PulseDialog):
    """The form behind "Add exercise".

    Only the name is required. Sets, reps, load and rest are left out of the
    saved record when they are left blank, so a plan that says "Easy spin"
    stores exactly that instead of a row of zeros.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        exercise: WorkoutExercise | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = exercise is not None
        super().__init__(
            theme,
            title="Edit exercise" if editing else "Add exercise",
            subtitle=(
                "Change this step of the plan."
                if editing
                else "Only the name is needed. Leave the rest blank if it does not apply."
            ),
            submit_text="Save exercise" if editing else "Add exercise",
            width=460,
            parent=parent,
        )
        self._editing = exercise

        # -------------------------------------------------------------- name
        self._name = QLineEdit(self)
        self._name.setMaxLength(_MAX_NAME)
        self._name.setPlaceholderText("Goblet squat")
        self._name_field = FormField(
            "Exercise",
            self._name,
            validator=lambda: None
            if self._name.text().strip()
            else "Give the exercise a name.",
            parent=self,
        )
        self.body.addWidget(self._name_field)

        # -------------------------------------------------------- sets + reps
        self._sets = QSpinBox(self)
        self._sets.setRange(_UNSET, 50)
        self._sets.setSpecialValueText("Not set")
        self._sets.setValue(_UNSET)

        self._reps = QLineEdit(self)
        self._reps.setMaxLength(_MAX_REPS)
        self._reps.setPlaceholderText("8-12")

        prescription = hbox(spacing=12)
        prescription.addWidget(
            FormField("Sets", self._sets, parent=self), 1, Qt.AlignmentFlag.AlignTop
        )
        prescription.addWidget(
            FormField(
                "Reps or time",
                self._reps,
                hint='Anything real: "10", "8-12", "45 s"',
                parent=self,
            ),
            1,
            Qt.AlignmentFlag.AlignTop,
        )
        self.body.addLayout(prescription)

        # -------------------------------------------------------- load + rest
        self._load = QLineEdit(self)
        self._load.setMaxLength(_MAX_LOAD)
        self._load.setPlaceholderText("Bodyweight")

        self._rest = QSpinBox(self)
        self._rest.setRange(_UNSET, 3600)
        self._rest.setSingleStep(15)
        self._rest.setSuffix(" s")
        self._rest.setSpecialValueText("Not set")
        self._rest.setValue(_UNSET)

        measures = hbox(spacing=12)
        measures.addWidget(
            FormField("Load", self._load, parent=self), 1, Qt.AlignmentFlag.AlignTop
        )
        measures.addWidget(
            FormField("Rest", self._rest, parent=self), 1, Qt.AlignmentFlag.AlignTop
        )
        self.body.addLayout(measures)

        # ------------------------------------------------------------- notes
        self._notes = QPlainTextEdit(self)
        self._notes.setPlaceholderText("Cue to remember (optional)")
        self._notes.setFixedHeight(62)
        self._notes_field = FormField(
            "Notes",
            self._notes,
            hint=f"Up to {_MAX_NOTES} characters",
            validator=lambda: None
            if len(self._notes.toPlainText()) <= _MAX_NOTES
            else f"Notes are limited to {_MAX_NOTES} characters.",
            parent=self,
        )
        self.body.addWidget(self._notes_field)

        if exercise is not None:
            self._load_exercise(exercise)
        self._name.setFocus(Qt.FocusReason.OtherFocusReason)

    # -------------------------------------------------------------- loading

    def _load_exercise(self, exercise: WorkoutExercise) -> None:
        self._name.setText(exercise.name)
        self._sets.setValue(exercise.sets or _UNSET)
        self._reps.setText(exercise.reps or "")
        self._load.setText(exercise.load_note or "")
        self._rest.setValue(exercise.rest_seconds if exercise.rest_seconds is not None else _UNSET)
        self._notes.setPlainText(exercise.notes or "")

    # ------------------------------------------------------------ validation

    def validate(self) -> list[str]:
        self.clear_message()
        problems = [
            problem
            for problem in (
                self._name_field.validate(),
                self._notes_field.validate(),
            )
            if problem
        ]
        return problems

    # --------------------------------------------------------------- result

    def result_exercise(self) -> WorkoutExercise:
        """The exercise the form describes, validated by the model."""
        reps = self._reps.text().strip()
        load = self._load.text().strip()
        notes = self._notes.toPlainText().strip()
        return WorkoutExercise(
            id=self._editing.id if self._editing else None,
            workout_id=self._editing.workout_id if self._editing else None,
            position=self._editing.position if self._editing else 0,
            name=self._name.text().strip(),
            sets=self._sets.value() or None,
            reps=reps or None,
            load_note=load or None,
            rest_seconds=self._rest.value() or None,
            notes=notes or None,
        )


__all__ = ["ExerciseDialog"]
