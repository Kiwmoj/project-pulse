"""Write an entry, or edit one that is already there."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from pulse.data.models import MAX_TAGS, JournalEntry, clean_tags
from pulse.services.journal_service import MOOD_WORDS
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption
from pulse.ui.widgets.layout_helpers import hbox
from pulse.ui.widgets.segmented import SegmentedControl

_MAX_BODY = 4000


class JournalDialog(PulseDialog):
    """The form behind "Write an entry", and behind editing one.

    Nothing here is filled in for the student except what they already
    wrote: Pulse does not draft an entry, and does not guess a mood from
    the day's training.
    """

    def __init__(
        self,
        theme: ThemeManager,
        *,
        entry: JournalEntry | None = None,
        activities: tuple[tuple[int, str], ...] = (),
        known_tags: tuple[str, ...] = (),
        today: date | None = None,
        parent: QWidget | None = None,
    ) -> None:
        editing = entry is not None
        super().__init__(
            theme,
            title="Edit this entry" if editing else "Write an entry",
            subtitle=(
                "The date stays as it was. Pulse notes that it was edited."
                if editing
                else "How it went, in your own words. Everything but the "
                "writing is optional."
            ),
            submit_text="Save" if editing else "Write it",
            width=520,
            parent=parent,
        )
        self._editing = entry
        self._today = today or date.today()

        self._title = QLineEdit(self)
        self._title.setMaxLength(80)
        self._title.setPlaceholderText("Hill repeats (optional)")
        self.body.addWidget(FormField("Title", self._title, parent=self))

        self._text = QPlainTextEdit(self)
        self._text.setPlaceholderText("How did it go?")
        self._text.setMinimumHeight(140)
        self._body_field = FormField(
            "Entry",
            self._text,
            validator=lambda: None
            if self._text.toPlainText().strip()
            else "An entry needs something written in it.",
            parent=self,
        )
        self.body.addWidget(self._body_field)

        self._day = QDateEdit(self)
        self._day.setCalendarPopup(True)
        self._day.setDisplayFormat("d MMM yyyy")
        self._day.setDate(QDate(self._today.year, self._today.month, self._today.day))
        self._day.setMaximumDate(QDate(self._today.year, self._today.month, self._today.day))

        self._mood = SegmentedControl(
            ((("Not said"), ""),) + tuple((word, str(step)) for step, word in enumerate(MOOD_WORDS, 1)),
            current="",
            parent=self,
        )

        row = hbox(spacing=12)
        row.addWidget(FormField("Day", self._day, parent=self), 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        self.body.addLayout(row)
        self.body.addWidget(FormField("How it felt", self._mood, parent=self))

        self._tags = QLineEdit(self)
        self._tags.setPlaceholderText("hills, long run, pb")
        hint = (
            f"Up to {MAX_TAGS}, separated by commas"
            if not known_tags
            else f"Up to {MAX_TAGS}, separated by commas. Already in use: "
            + ", ".join(known_tags[:6])
        )
        self.body.addWidget(FormField("Tags", self._tags, hint=hint, parent=self))

        self._activity = QComboBox(self)
        self._activity.addItem("Nothing in particular", None)
        for activity_id, label in activities:
            self._activity.addItem(label, activity_id)
        if activities or (entry and entry.activity_id):
            self.body.addWidget(
                FormField(
                    "Reflecting on",
                    self._activity,
                    hint="Links this entry to something you recorded",
                    parent=self,
                )
            )

        self._milestone = QCheckBox("Mark this as a personal milestone", self)
        self.body.addWidget(self._milestone)
        self.body.addWidget(
            caption(
                "Entries stay in your local database. Pulse never writes one "
                "for you and never sends one anywhere.",
                parent=self,
                wrap=True,
            )
        )

        if entry is not None:
            self._load(entry)
        self._text.setFocus()

    # -------------------------------------------------------------- loading

    def _load(self, entry: JournalEntry) -> None:
        self._title.setText(entry.title or "")
        self._text.setPlainText(entry.body)
        self._day.setDate(
            QDate(entry.entry_date.year, entry.entry_date.month, entry.entry_date.day)
        )
        self._day.setMaximumDate(
            QDate(max(self._today, entry.entry_date).year,
                  max(self._today, entry.entry_date).month,
                  max(self._today, entry.entry_date).day)
        )
        self._mood.set_current(str(entry.mood) if entry.mood else "")
        self._tags.setText(", ".join(entry.tags))
        self._milestone.setChecked(entry.is_milestone)
        if entry.activity_id is not None:
            index = self._activity.findData(entry.activity_id)
            if index >= 0:
                self._activity.setCurrentIndex(index)

    # ------------------------------------------------------------ the result

    def validate(self) -> list[str]:
        self.clear_message()
        problem = self._body_field.validate()
        return [problem] if problem else []

    def result_entry(self) -> JournalEntry:
        picked = self._day.date()
        mood = self._mood.current
        return JournalEntry(
            id=self._editing.id if self._editing else None,
            entry_date=date(picked.year(), picked.month(), picked.day()),
            title=self._title.text().strip() or None,
            body=self._text.toPlainText().strip()[:_MAX_BODY],
            mood=int(mood) if mood else None,
            tags=clean_tags(self._tags.text().split(",")),
            activity_id=self._activity.currentData(),
            is_milestone=self._milestone.isChecked(),
            created_at=self._editing.created_at if self._editing else None,
        )


__all__ = ["JournalDialog"]
