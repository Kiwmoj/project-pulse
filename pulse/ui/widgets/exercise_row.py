"""One exercise in a plan, shown the same way wherever it appears.

The plan editor and the plan card both list the same exercises, so they share
this row. In the editor it carries the controls that reorder and change it; on
a card it is read-only. A measurement that was never given is left out rather
than shown as a zero.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.data.models import WorkoutExercise
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


class ExerciseRow(QFrame):
    """One exercise, optionally with the editor's controls."""

    edit_requested = Signal(int)
    delete_requested = Signal(int)
    move_requested = Signal(int, int)

    def __init__(
        self,
        exercise: WorkoutExercise,
        theme: ThemeManager,
        *,
        index: int = 0,
        show_actions: bool = False,
        can_move_up: bool = False,
        can_move_down: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.exercise = exercise
        self.index = index
        self.setObjectName("ExerciseRow")

        padding = max(8, theme.metrics.card_padding - 8)
        layout = hbox(self, margins=(padding, padding - 3, padding, padding - 3), spacing=11)

        layout.addWidget(
            styled_label(str(index + 1), "ExerciseOrdinal", parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        text = vbox(spacing=2)
        text.addWidget(styled_label(exercise.name, "ExerciseName", parent=self, wrap=True))
        detail = exercise.detail()
        if detail:
            text.addWidget(styled_label(detail, "ExerciseDetail", parent=self, wrap=True))
        if exercise.notes:
            text.addWidget(
                styled_label(exercise.notes, "ExerciseNote", parent=self, wrap=True)
            )
        layout.addLayout(text, 1)

        if show_actions:
            actions = hbox(spacing=2)
            up = IconButton("chevron-up", theme, tooltip="Move up", parent=self)
            up.setEnabled(can_move_up)
            up.clicked.connect(lambda: self.move_requested.emit(self.index, -1))
            down = IconButton("chevron-down", theme, tooltip="Move down", parent=self)
            down.setEnabled(can_move_down)
            down.clicked.connect(lambda: self.move_requested.emit(self.index, 1))
            edit = IconButton("edit", theme, tooltip="Edit this exercise", parent=self)
            edit.clicked.connect(lambda: self.edit_requested.emit(self.index))
            remove = IconButton(
                "trash", theme, tooltip="Remove this exercise", danger=True, parent=self
            )
            remove.clicked.connect(lambda: self.delete_requested.emit(self.index))
            for button in (up, down, edit, remove):
                actions.addWidget(button)
            layout.addLayout(actions, 0)

        sync_height_for_width(self)


__all__ = ["ExerciseRow"]
