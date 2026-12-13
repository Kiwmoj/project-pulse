"""Log a strength session: what was done, set by set.

This is the one place a set is written down, and it writes what happened
rather than what was asked for. A plan's prescription fills the rows in as a
starting point, because confirming "3 x 8 at 16 kg" is quicker than typing it,
but every number is editable and a set that was not done is removed rather
than left standing.

The session itself is recorded as an ordinary activity through the same
service as everywhere else, so it lands in the one feed and the one weekly
chart. Only the sets are new.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from pulse.core.datetime_utils import today
from pulse.data.models import Activity, Exercise, ExerciseSet
from pulse.services.catalog import ACTIVITY_TYPE_CHOICES, activity_type, workout_focus
from pulse.services.strength_service import LoggedSession
from pulse.services.training_service import TrainingPlan
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.rest_timer import DEFAULT_REST_SECONDS, RestTimer
from pulse.ui.widgets.segmented import SegmentedControl

_MAX_TITLE = 80
_MAX_NOTES = 500
_LIST_MAX_HEIGHT = 260
#: ``0`` in a reps or weight box means "not recorded", not "zero".
_UNSET = 0

INTENSITY_CHOICES: tuple[tuple[str, str], ...] = (
    ("Low", "low"),
    ("Moderate", "moderate"),
    ("High", "high"),
)


class SetRow(QFrame):
    """One set: how many reps, at what weight. Both optional."""

    remove_requested = Signal(object)

    def __init__(
        self,
        number: int,
        theme: ThemeManager,
        *,
        reps: int | None = None,
        weight_kg: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("SetRow")
        layout = hbox(self, margins=(8, 5, 8, 5), spacing=8)

        self._number = styled_label(str(number), "SetNumber", parent=self)
        layout.addWidget(self._number)

        self.reps = QSpinBox(self)
        self.reps.setRange(_UNSET, 1000)
        self.reps.setSpecialValueText("Reps")
        self.reps.setToolTip("How many repetitions. Left blank if it was held for time.")
        self.reps.setValue(reps if reps is not None else _UNSET)
        layout.addWidget(self.reps, 1)

        self.weight = QDoubleSpinBox(self)
        self.weight.setRange(float(_UNSET), 1000.0)
        self.weight.setDecimals(1)
        self.weight.setSingleStep(2.5)
        self.weight.setSuffix(" kg")
        self.weight.setSpecialValueText("Bodyweight")
        self.weight.setToolTip("Weight used. Left as bodyweight if none was added.")
        self.weight.setValue(weight_kg if weight_kg is not None else float(_UNSET))
        layout.addWidget(self.weight, 1)

        remove = IconButton(
            "trash", theme, tooltip="Remove this set", danger=True, parent=self
        )
        remove.clicked.connect(lambda: self.remove_requested.emit(self))
        layout.addWidget(remove)

    def set_number(self, number: int) -> None:
        self._number.setText(str(number))

    @property
    def recorded_reps(self) -> int | None:
        value = self.reps.value()
        return None if value == _UNSET else value

    @property
    def recorded_weight(self) -> float | None:
        value = self.weight.value()
        return None if value == _UNSET else value


class ExerciseBlock(QFrame):
    """One movement inside the session, and the sets done of it."""

    remove_requested = Signal(object)
    rest_requested = Signal(int)

    def __init__(
        self,
        name: str,
        theme: ThemeManager,
        *,
        exercise_id: int | None = None,
        rest_seconds: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("ExerciseRow")
        self.exercise_name = name
        self.exercise_id = exercise_id
        self._rest_seconds = rest_seconds
        self._rows: list[SetRow] = []

        layout = vbox(self, margins=(10, 8, 10, 10), spacing=7)

        head = hbox(spacing=8)
        head.addWidget(styled_label(name, "ExerciseName", parent=self))
        head.addStretch(1)
        if rest_seconds:
            rest = QPushButton(f"Rest {rest_seconds} s", self)
            rest.setObjectName("LinkButton")
            rest.setCursor(Qt.CursorShape.PointingHandCursor)
            rest.setToolTip("Set the rest timer to what this plan asks for")
            rest.clicked.connect(lambda: self.rest_requested.emit(rest_seconds or 0))
            head.addWidget(rest)
        drop = IconButton(
            "trash",
            theme,
            tooltip=f"Remove {name} from this session",
            danger=True,
            parent=self,
        )
        drop.clicked.connect(lambda: self.remove_requested.emit(self))
        head.addWidget(drop)
        layout.addLayout(head)

        self._rows_host = QFrame(self)
        self._rows_layout = vbox(self._rows_host, margins=0, spacing=5)
        layout.addWidget(self._rows_host)

        add = QPushButton("Add set", self)
        add.setObjectName("GhostButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(lambda: self.add_set())
        layout.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)

    def add_set(self, *, reps: int | None = None, weight_kg: float | None = None) -> SetRow:
        row = SetRow(
            len(self._rows) + 1,
            self._theme,
            reps=reps,
            weight_kg=weight_kg,
            parent=self._rows_host,
        )
        row.remove_requested.connect(self._remove_row)
        self._rows.append(row)
        self._rows_layout.addWidget(row)
        return row

    def _remove_row(self, row: SetRow) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self._rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        for index, remaining in enumerate(self._rows, start=1):
            remaining.set_number(index)

    @property
    def rows(self) -> list[SetRow]:
        return list(self._rows)

    @property
    def has_sets(self) -> bool:
        return bool(self._rows)


class SessionDialog(PulseDialog):
    """The form behind "Log a session"."""

    def __init__(
        self,
        theme: ThemeManager,
        *,
        plan: TrainingPlan | None = None,
        session: LoggedSession | None = None,
        catalogue: list[Exercise] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = session is not None
        super().__init__(
            theme,
            title="Edit session" if editing else "Log a session",
            subtitle=(
                "Change what was recorded."
                if editing
                else (
                    f"What you actually did of {plan.name}."
                    if plan is not None
                    else "What you actually did, set by set."
                )
            ),
            submit_text="Save session" if editing else "Log session",
            width=560,
            parent=parent,
        )
        self._editing = session
        self._plan = plan
        self._catalogue = catalogue or []
        self._blocks: list[ExerciseBlock] = []
        self._workout_id = (
            session.activity.workout_id if session else (plan.id if plan else None)
        )

        # ------------------------------------------------------------- title
        self._title = QLineEdit(self)
        self._title.setMaxLength(_MAX_TITLE)
        self._title.setPlaceholderText("Lower body")
        self._title_field = FormField(
            "What did you do?",
            self._title,
            validator=lambda: None
            if self._title.text().strip()
            else "Give the session a name.",
            parent=self,
        )
        self.body.addWidget(self._title_field)

        # ------------------------------------------------------- type + date
        row = hbox(spacing=12)
        self._type = QComboBox(self)
        for label, key in ACTIVITY_TYPE_CHOICES:
            self._type.addItem(label, key)
        row.addWidget(FormField("Type", self._type, parent=self), 1, Qt.AlignmentFlag.AlignTop)

        self._date = QDateEdit(self)
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("d MMM yyyy")
        self._date.setDate(QDate.currentDate())
        self._date.setMaximumDate(QDate.currentDate())
        self._date_field = FormField(
            "When", self._date, validator=self._check_date, parent=self
        )
        row.addWidget(self._date_field, 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        # -------------------------------------------------- duration + effort
        measures = hbox(spacing=12)
        self._duration = QSpinBox(self)
        self._duration.setRange(0, 1440)
        self._duration.setSuffix(" min")
        self._duration.setValue(plan.planned_minutes if plan else 45)
        self._duration_field = FormField(
            "Duration",
            self._duration,
            validator=lambda: None
            if self._duration.value() > 0
            else "A session needs a duration of at least one minute.",
            parent=self,
        )
        measures.addWidget(self._duration_field, 1, Qt.AlignmentFlag.AlignTop)
        self._intensity = SegmentedControl(INTENSITY_CHOICES, current="moderate", parent=self)
        measures.addWidget(
            FormField("Effort", self._intensity, parent=self), 1, Qt.AlignmentFlag.AlignTop
        )
        self.body.addLayout(measures)

        # --------------------------------------------------------- exercises
        self.body.addWidget(caption("SETS", parent=self))
        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("ExerciseScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setMaximumHeight(_LIST_MAX_HEIGHT)
        self._list_host = QFrame(self._scroll)
        self._list_layout = vbox(self._list_host, margins=0, spacing=8)
        self._scroll.setWidget(self._list_host)
        self.body.addWidget(self._scroll)

        self._empty_note = caption(
            "No exercises yet. Add one below and record the sets you did.",
            parent=self,
            wrap=True,
        )
        self.body.addWidget(self._empty_note)

        picker = hbox(spacing=8)
        self._picker = QComboBox(self)
        self._picker.setEditable(True)
        self._picker.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._picker.lineEdit().setPlaceholderText("Pick or type an exercise")
        for exercise in self._catalogue:
            self._picker.addItem(exercise.name, exercise.id)
        self._picker.setCurrentIndex(-1)
        picker.addWidget(self._picker, 1)

        add = QPushButton("Add exercise", self)
        add.setObjectName("GhostButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_from_picker)
        picker.addWidget(add)
        self.body.addLayout(picker)

        # ------------------------------------------------------------- rest
        self._rest = RestTimer(theme, seconds=DEFAULT_REST_SECONDS, parent=self)
        self.body.addWidget(self._rest)

        # ------------------------------------------------------------- notes
        self._notes = QPlainTextEdit(self)
        self._notes.setPlaceholderText("How did it go? (optional)")
        self._notes.setFixedHeight(64)
        self.body.addWidget(FormField("Notes", self._notes, parent=self))

        if session is not None:
            self._load_session(session)
        elif plan is not None:
            self._load_plan(plan)
        self._sync_empty()
        self._title.setFocus()

    # -------------------------------------------------------------- loading

    def _load_plan(self, plan: TrainingPlan) -> None:
        """Fill in from the plan, as a starting point to confirm or change."""
        self._title.setText(plan.name)
        index = self._type.findData(workout_focus(plan.focus).activity_type)
        if index >= 0:
            self._type.setCurrentIndex(index)
        for exercise in plan.exercises:
            block = self._add_block(
                exercise.name,
                exercise_id=exercise.exercise_id,
                rest_seconds=exercise.rest_seconds,
            )
            for _ in range(exercise.sets or 1):
                block.add_set(reps=_first_number(exercise.reps))

    def _load_session(self, session: LoggedSession) -> None:
        activity = session.activity
        self._title.setText(activity.title)
        index = self._type.findData(activity.activity_type)
        if index >= 0:
            self._type.setCurrentIndex(index)
        self._date.setDate(QDate(activity.occurred_on.year, activity.occurred_on.month, activity.occurred_on.day))
        self._duration.setValue(activity.duration_minutes)
        self._intensity.set_current(activity.intensity)
        self._notes.setPlainText(activity.notes or "")

        blocks: dict[str, ExerciseBlock] = {}
        for logged in session.sets:
            block = blocks.get(logged.exercise_name)
            if block is None:
                block = self._add_block(
                    logged.exercise_name, exercise_id=logged.exercise_id
                )
                blocks[logged.exercise_name] = block
            block.add_set(reps=logged.reps, weight_kg=logged.weight_kg)

    # ------------------------------------------------------------ exercises

    def _add_block(
        self,
        name: str,
        *,
        exercise_id: int | None = None,
        rest_seconds: int | None = None,
    ) -> ExerciseBlock:
        block = ExerciseBlock(
            name,
            self._theme,
            exercise_id=exercise_id,
            rest_seconds=rest_seconds,
            parent=self._list_host,
        )
        block.remove_requested.connect(self._remove_block)
        block.rest_requested.connect(self._rest.set_seconds)
        self._blocks.append(block)
        self._list_layout.addWidget(block)
        self._sync_empty()
        return block

    def _add_from_picker(self) -> None:
        name = self._picker.currentText().strip()
        if not name:
            self.show_message("Pick an exercise, or type a new one.")
            return
        index = self._picker.findText(name, Qt.MatchFlag.MatchFixedString)
        exercise_id = self._picker.itemData(index) if index >= 0 else None
        block = self._add_block(name, exercise_id=exercise_id)
        block.add_set()
        self._picker.setCurrentIndex(-1)
        self._picker.clearEditText()
        self.clear_message()

    def _remove_block(self, block: ExerciseBlock) -> None:
        if block not in self._blocks:
            return
        self._blocks.remove(block)
        self._list_layout.removeWidget(block)
        block.setParent(None)
        block.deleteLater()
        self._sync_empty()

    def _sync_empty(self) -> None:
        self._empty_note.setVisible(not self._blocks)
        self._scroll.setVisible(bool(self._blocks))

    # ----------------------------------------------------------- validation

    def _check_date(self) -> str | None:
        if self._date.date().toPython() > today():
            return "A session cannot be recorded in the future."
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
        empty = [block.exercise_name for block in self._blocks if not block.has_sets]
        if empty:
            problems.append(
                f"{empty[0]} has no sets on it. Add one, or remove the exercise."
            )
        return problems

    # --------------------------------------------------------------- result

    def result_activity(self) -> Activity:
        notes = self._notes.toPlainText().strip()[:_MAX_NOTES]
        occurred: date = self._date.date().toPython()
        info = activity_type(self._type.currentData())
        return Activity(
            id=self._editing.activity.id if self._editing else None,
            title=self._title.text().strip(),
            activity_type=info.key,
            occurred_on=occurred,
            duration_minutes=self._duration.value(),
            intensity=self._intensity.current,
            notes=notes or None,
            workout_id=self._workout_id,
        )

    def result_sets(self) -> list[ExerciseSet]:
        """The sets the form describes, numbered from one within each movement."""
        logged: list[ExerciseSet] = []
        for position, block in enumerate(self._blocks):
            for number, row in enumerate(block.rows, start=1):
                logged.append(
                    ExerciseSet(
                        exercise_id=block.exercise_id,
                        exercise_name=block.exercise_name,
                        position=position,
                        set_number=number,
                        reps=row.recorded_reps,
                        weight_kg=row.recorded_weight,
                    )
                )
        return logged


def _first_number(reps: str | None) -> int | None:
    """``"8-12"`` -> ``8``. A prescription in words gives no starting number."""
    if not reps:
        return None
    digits = ""
    for character in reps.strip():
        if character.isdigit():
            digits += character
        elif digits:
            break
    return int(digits) if digits else None


__all__ = ["ExerciseBlock", "SessionDialog", "SetRow"]
