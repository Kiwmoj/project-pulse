"""One training plan as a card: what it is, what is in it, and its real use.

Everything on the card is read from stored records. "Used" means sessions that
were actually recorded from this plan; a plan that has produced none says so
in words rather than showing a zero that reads like a measurement.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_duration, format_relative_date
from pulse.services.catalog import WorkoutFocusInfo, workout_focus
from pulse.services.training_service import TrainingPlan
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.chip import CategoryChip
from pulse.ui.widgets.exercise_row import ExerciseRow
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import divider, hbox, sync_height_for_width, vbox


class PlanCard(QFrame):
    """A plan, its exercises and the sessions it has produced."""

    start_requested = Signal(int)
    edit_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(
        self,
        plan: TrainingPlan,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.plan = plan
        self._theme = theme
        self.setObjectName("PlanCard")

        info = workout_focus(plan.focus)
        padding = theme.metrics.card_padding
        layout = vbox(self, margins=padding, spacing=11)

        layout.addLayout(self._build_header(plan, info, theme))
        if plan.description:
            layout.addWidget(
                styled_label(plan.description, "PlanDescription", parent=self, wrap=True)
            )
        layout.addWidget(divider(parent=self))
        layout.addLayout(self._build_facts(plan))
        layout.addWidget(self._build_exercises(plan, theme))
        layout.addWidget(self._build_usage(plan))
        layout.addLayout(self._build_actions(plan))

        sync_height_for_width(self)

    # ---------------------------------------------------------------- header

    def _build_header(
        self,
        plan: TrainingPlan,
        info: WorkoutFocusInfo,
        theme: ThemeManager,
    ):
        header = hbox(spacing=12)
        header.addWidget(
            IconTile(info.icon, theme, role=info.color_role, parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        text = vbox(spacing=5)
        text.addWidget(styled_label(plan.name, "PlanTitle", parent=self, wrap=True))
        meta = hbox(spacing=8)
        meta.addWidget(CategoryChip(info.label, info.color_role, theme, parent=self))
        meta.addWidget(
            styled_label(
                f"Target {format_duration(plan.planned_minutes)}", "PlanMeta", parent=self
            )
        )
        meta.addStretch(1)
        text.addLayout(meta)
        header.addLayout(text, 1)

        if plan.id is not None:
            controls = hbox(spacing=2)
            edit = IconButton("edit", theme, tooltip="Edit this plan", parent=self)
            edit.clicked.connect(lambda: self.edit_requested.emit(plan.id))
            remove = IconButton(
                "trash", theme, tooltip="Delete this plan", danger=True, parent=self
            )
            remove.clicked.connect(lambda: self.delete_requested.emit(plan.id))
            controls.addWidget(edit)
            controls.addWidget(remove)
            header.addLayout(controls, 0)
        return header

    # ----------------------------------------------------------------- facts

    def _build_facts(self, plan: TrainingPlan):
        """The three figures a plan actually has, each one counted."""
        facts = hbox(spacing=22)
        facts.addWidget(
            _PlanStat(
                str(plan.exercise_count) if plan.has_exercises else "-",
                "Exercises",
                parent=self,
            )
        )
        facts.addWidget(
            _PlanStat(
                str(plan.usage.sessions) if plan.usage.has_been_used else "-",
                "Sessions",
                parent=self,
            )
        )
        facts.addWidget(
            _PlanStat(
                format_duration(plan.usage.total_minutes)
                if plan.usage.has_been_used
                else "-",
                "Recorded",
                parent=self,
            )
        )
        facts.addStretch(1)
        return facts

    # ------------------------------------------------------------- exercises

    def _build_exercises(self, plan: TrainingPlan, theme: ThemeManager) -> QWidget:
        host = QFrame(self)
        layout = vbox(host, margins=0, spacing=6)
        if not plan.has_exercises:
            layout.addWidget(
                caption(
                    "No exercises listed. Edit the plan to write them in, or start "
                    "it as it is.",
                    parent=host,
                    wrap=True,
                )
            )
            sync_height_for_width(host)
            return host

        for index, exercise in enumerate(plan.exercises):
            layout.addWidget(ExerciseRow(exercise, theme, index=index, parent=host))
        sync_height_for_width(host)
        return host

    # ----------------------------------------------------------------- usage

    def _build_usage(self, plan: TrainingPlan) -> QWidget:
        """One sentence on when this plan was last actually used."""
        host = QFrame(self)
        layout = vbox(host, margins=0, spacing=3)
        usage = plan.usage

        if not usage.has_been_used:
            layout.addWidget(
                caption(
                    "Not used yet. Starting it records a session, and that session "
                    "appears here and in your activity feed.",
                    parent=host,
                    wrap=True,
                )
            )
            sync_height_for_width(host)
            return host

        times = "once" if usage.sessions == 1 else f"{usage.sessions} times"
        last = format_relative_date(usage.last_used) if usage.last_used else "-"
        layout.addWidget(
            styled_label(
                f"Used {times}, last recorded {last}. "
                f"{format_duration(usage.average_minutes)} a session on average.",
                "PlanUsage",
                parent=host,
                wrap=True,
            )
        )
        for session in usage.recent:
            layout.addWidget(
                caption(
                    f"{format_relative_date(session.occurred_on)}  -  "
                    f"{session.title}  -  {format_duration(session.duration_minutes)}",
                    parent=host,
                    wrap=True,
                )
            )
        sync_height_for_width(host)
        return host

    # --------------------------------------------------------------- actions

    def _build_actions(self, plan: TrainingPlan):
        actions = hbox(spacing=8)
        start = QPushButton("Start session", self)
        start.setObjectName("PrimaryButton")
        start.setCursor(Qt.CursorShape.PointingHandCursor)
        start.setEnabled(plan.id is not None)
        if plan.id is not None:
            start.clicked.connect(lambda: self.start_requested.emit(plan.id))
        actions.addWidget(start)
        actions.addStretch(1)
        return actions


class _PlanStat(QFrame):
    """A counted figure with its label, along the top of a plan card."""

    def __init__(self, value: str, label: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = vbox(self, margins=0, spacing=1)
        layout.addWidget(styled_label(value, "PlanStatValue", parent=self))
        layout.addWidget(styled_label(label, "PlanStatLabel", parent=self))


__all__ = ["PlanCard"]
