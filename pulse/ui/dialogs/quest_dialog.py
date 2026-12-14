"""Write a quest of your own, or change one already taken on.

A quest is the student's to define: what it asks, how much of it, which kind
of activity counts, and whether it has a deadline at all. The form says in
words where the number will come from, because a challenge whose progress
appears from nowhere cannot be trusted.
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QWidget,
)

from pulse.data.models import Quest
from pulse.services.catalog import ACTIVITY_TYPE_CHOICES
from pulse.services.quest_service import MANUAL, METRIC_CHOICES, unit_for
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption
from pulse.ui.widgets.layout_helpers import hbox

_MAX_TITLE = 80
_MAX_DETAIL = 300
#: The default deadline for a quest written from scratch.
_DEFAULT_DAYS = 7


class QuestDialog(PulseDialog):
    """The form behind "New quest", and behind editing one."""

    def __init__(
        self,
        theme: ThemeManager,
        *,
        quest: Quest | None = None,
        today: date | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = quest is not None
        super().__init__(
            theme,
            title="Edit quest" if editing else "Set yourself a quest",
            subtitle=(
                "Change what this one asks. Quests are meant to be adaptable."
                if editing
                else "Decide what it asks and how long you have. Nothing is "
                "compulsory and you can change it later."
            ),
            submit_text="Save quest" if editing else "Take it on",
            width=480,
            parent=parent,
        )
        self._editing = quest
        self._today = today or date.today()

        # -------------------------------------------------------------- title
        self._title = QLineEdit(self)
        self._title.setMaxLength(_MAX_TITLE)
        self._title.setPlaceholderText("Swim twice a week")
        self._title_field = FormField(
            "Quest",
            self._title,
            hint="What you are taking on, in your own words",
            validator=lambda: None
            if self._title.text().strip()
            else "Give the quest a name.",
            parent=self,
        )
        self.body.addWidget(self._title_field)

        # ------------------------------------------------------------- detail
        self._detail = QPlainTextEdit(self)
        self._detail.setPlaceholderText("Anything worth remembering about it (optional)")
        self._detail.setFixedHeight(66)
        self.body.addWidget(FormField("Notes", self._detail, parent=self))

        # ------------------------------------------------------- metric + target
        self._metric = QComboBox(self)
        for label, key in METRIC_CHOICES:
            self._metric.addItem(label, key)
        # A combo asks for the width of its longest option, and "Kinds of
        # activity never tried before" is long enough to make this dialog
        # 800 pixels wide beside the target field. It asks for a sensible
        # width instead; the popup still shows every option in full.
        self._metric.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._metric.setMinimumContentsLength(22)
        self._metric.currentIndexChanged.connect(self._sync_metric)

        self._target = QSpinBox(self)
        self._target.setRange(1, 10000)
        self._target.setValue(3)
        self._target.valueChanged.connect(self._sync_metric)

        row = hbox(spacing=12)
        row.addWidget(
            FormField("Counted as", self._metric, parent=self), 2, Qt.AlignmentFlag.AlignTop
        )
        row.addWidget(FormField("How many", self._target, parent=self), 1, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        # --------------------------------------------------------------- kind
        self._kind = QComboBox(self)
        self._kind.addItem("Any activity", None)
        for label, key in ACTIVITY_TYPE_CHOICES:
            self._kind.addItem(label, key)
        self._kind_field = FormField(
            "Only this kind",
            self._kind,
            hint="Leave it on any to count everything you record",
            parent=self,
        )
        self.body.addWidget(self._kind_field)

        # ----------------------------------------------------------- deadline
        self._has_deadline = QCheckBox("Give it a deadline", self)
        self._has_deadline.setChecked(True)
        self._has_deadline.toggled.connect(self._sync_deadline)
        self.body.addWidget(self._has_deadline)

        self._ends = QDateEdit(self)
        self._ends.setCalendarPopup(True)
        self._ends.setDisplayFormat("d MMM yyyy")
        self._ends.setMinimumDate(QDate(self._today.year, self._today.month, self._today.day))
        default_end = self._today + timedelta(days=_DEFAULT_DAYS - 1)
        self._ends.setDate(QDate(default_end.year, default_end.month, default_end.day))
        self._ends_field = FormField(
            "Last day",
            self._ends,
            hint="A window that runs out is not a failure - you can take it on again",
            parent=self,
        )
        self.body.addWidget(self._ends_field)

        # -------------------------------------------------------- explanation
        self._source = caption("", parent=self, wrap=True)
        self.body.addWidget(self._source)

        if quest is not None:
            self._load(quest)
        self._sync_metric()
        self._title.setFocus()

    # ------------------------------------------------------------- behaviour

    def _sync_metric(self) -> None:
        """Say where the number will come from, in the form itself."""
        metric = self._metric.currentData()
        target = self._target.value()
        unit = unit_for(metric, target)
        self._target.setSuffix(f" {unit}")
        manual = metric == MANUAL
        self._kind_field.setVisible(not manual)
        if manual:
            self._source.setText(
                "You mark the steps off yourself, with the day and a note. "
                "Pulse will not guess at this one."
            )
        else:
            kind = self._kind.currentData()
            named = self._kind.currentText().lower() if kind else "any kind"
            self._source.setText(
                f"Counted from the sessions you record ({named}) between the day "
                "you take this on and its last day. Sessions already recorded do "
                "not count towards it."
            )

    def _sync_deadline(self, checked: bool) -> None:
        self._ends_field.setVisible(checked)

    def _load(self, quest: Quest) -> None:
        self._title.setText(quest.title)
        self._detail.setPlainText(quest.detail)
        index = self._metric.findData(quest.metric)
        if index >= 0:
            self._metric.setCurrentIndex(index)
        self._target.setValue(quest.target)
        kind = self._kind.findData(quest.activity_type)
        self._kind.setCurrentIndex(max(0, kind))
        self._has_deadline.setChecked(quest.ends_on is not None)
        self._ends_field.setVisible(quest.ends_on is not None)
        if quest.ends_on is not None:
            # An existing deadline may be in the past; the form must still show it.
            self._ends.setMinimumDate(QDate(2000, 1, 1))
            self._ends.setDate(
                QDate(quest.ends_on.year, quest.ends_on.month, quest.ends_on.day)
            )

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        self.clear_message()
        problem = self._title_field.validate()
        return [problem] if problem else []

    # --------------------------------------------------------------- result

    def result_quest(self) -> Quest:
        """The quest the form describes, validated by the model."""
        metric = self._metric.currentData()
        ends_on = None
        if self._has_deadline.isChecked():
            picked = self._ends.date()
            ends_on = date(picked.year(), picked.month(), picked.day())
        return Quest(
            id=self._editing.id if self._editing else None,
            title=self._title.text().strip(),
            detail=self._detail.toPlainText().strip()[:_MAX_DETAIL],
            metric=metric,
            target=self._target.value(),
            activity_type=None if metric == MANUAL else self._kind.currentData(),
            status=self._editing.status if self._editing else "active",
            template=self._editing.template if self._editing else None,
            xp_reward=self._editing.xp_reward if self._editing else 0,
            starts_on=self._editing.starts_on if self._editing else None,
            ends_on=ends_on,
        )


class QuestStepDialog(PulseDialog):
    """Mark off one step on a quest Pulse cannot count on its own."""

    def __init__(
        self,
        theme: ThemeManager,
        *,
        quest: Quest,
        today: date | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme,
            title="Mark a step",
            subtitle=quest.title,
            submit_text="Record the step",
            width=420,
            parent=parent,
        )
        day = today or date.today()

        self._date = QDateEdit(self)
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("d MMM yyyy")
        self._date.setMaximumDate(QDate(day.year, day.month, day.day))
        self._date.setDate(QDate(day.year, day.month, day.day))
        self.body.addWidget(
            FormField(
                "When",
                self._date,
                hint="The day it happened, not the day you are writing it down",
                parent=self,
            )
        )

        self._note = QLineEdit(self)
        self._note.setMaxLength(200)
        self._note.setPlaceholderText("Played badminton with the club")
        self.body.addWidget(
            FormField("What you did", self._note, hint="Optional", parent=self)
        )
        self._note.setFocus()

    @property
    def day(self) -> date:
        picked = self._date.date()
        return date(picked.year(), picked.month(), picked.day())

    @property
    def note(self) -> str | None:
        return self._note.text().strip() or None


__all__ = ["QuestDialog", "QuestStepDialog"]
