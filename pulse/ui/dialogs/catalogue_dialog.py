"""Add or edit one movement in the exercise catalogue."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QWidget

from pulse.data.models import Exercise
from pulse.services.catalog import MUSCLE_GROUP_CHOICES
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager

_MAX_NAME = 80
_MAX_EQUIPMENT = 60
_MAX_NOTES = 300


class CatalogueDialog(PulseDialog):
    """The form behind "Add exercise" in the catalogue.

    A catalogue entry is the movement itself, not a prescription: it carries
    no sets, reps or weight, because those belong to the plan that asks for it
    and to the session that recorded it.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        exercise: Exercise | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = exercise is not None
        super().__init__(
            theme,
            title="Edit exercise" if editing else "Add an exercise",
            subtitle=(
                "Change how this movement is described."
                if editing
                else "Name the movement once and every plan and session can use it."
            ),
            submit_text="Save exercise" if editing else "Add to catalogue",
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
            hint="One entry per movement, however many plans use it",
            validator=lambda: None
            if self._name.text().strip()
            else "Give the exercise a name.",
            parent=self,
        )
        self.body.addWidget(self._name_field)

        # ------------------------------------------------------------- group
        self._group = QComboBox(self)
        for label, key in MUSCLE_GROUP_CHOICES:
            self._group.addItem(label, key)
        self.body.addWidget(FormField("Works", self._group, parent=self))

        # --------------------------------------------------------- equipment
        self._equipment = QLineEdit(self)
        self._equipment.setMaxLength(_MAX_EQUIPMENT)
        self._equipment.setPlaceholderText("Kettlebell")
        self.body.addWidget(
            FormField(
                "Equipment",
                self._equipment,
                hint="Left blank if it needs none",
                parent=self,
            )
        )

        # ------------------------------------------------------------- notes
        self._notes = QPlainTextEdit(self)
        self._notes.setPlaceholderText("A cue worth remembering (optional)")
        self._notes.setFixedHeight(72)
        self.body.addWidget(FormField("Notes", self._notes, parent=self))

        if exercise is not None:
            self._load(exercise)
        self._name.setFocus()

    # ------------------------------------------------------------- loading

    def _load(self, exercise: Exercise) -> None:
        self._name.setText(exercise.name)
        index = self._group.findData(exercise.muscle_group)
        if index >= 0:
            self._group.setCurrentIndex(index)
        self._equipment.setText(exercise.equipment or "")
        self._notes.setPlainText(exercise.notes or "")

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        self.clear_message()
        problem = self._name_field.validate()
        return [problem] if problem else []

    # --------------------------------------------------------------- result

    def result_exercise(self) -> Exercise:
        """The catalogue entry the form describes, validated by the model."""
        equipment = self._equipment.text().strip()
        notes = self._notes.toPlainText().strip()[:_MAX_NOTES]
        return Exercise(
            id=self._editing.id if self._editing else None,
            name=self._name.text().strip(),
            muscle_group=self._group.currentData(),
            equipment=equipment or None,
            notes=notes or None,
        )

    def show_name_problem(self, message: str) -> None:
        """Report a clash on the field that caused it, in words."""
        self._name_field.set_error(message)


__all__ = ["CatalogueDialog"]
