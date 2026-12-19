"""The edits syncing did not keep, shown to the student who made them.

Two computers editing the same record while both are offline means one of the
two edits has to lose. PULSE keeps the later one, and the server keeps the
earlier one in ``sync_conflicts`` rather than dropping it.

Keeping a value nobody can look at is only half an answer. Until this dialog
existed, a student whose Tuesday journal entry was quietly replaced by the
version from the school computer had no way to find out what the first one
said - the record was on the server, and the only route to it was asking
whoever ran the server to open the database. "Kept" and "thrown away" looked
exactly the same from where they were sitting.

So this lists them: what kind of record, which computer wrote it, when, and
what it actually said. It is read-only on purpose. Putting the old value back
is a second edit, and the student can make it themselves on the screen that
owns the record, where they can see what it would replace.
"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtWidgets import QFrame, QWidget

from pulse.services.account_service import ReplacedValue
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import vbox

NOTHING = (
    "Nothing has been replaced. Either you have used PULSE on one computer at "
    "a time, or the computers never disagreed about the same record."
)

EXPLANATION = (
    "When two computers change the same record before either of them has "
    "synced, PULSE keeps the later change. The earlier one is not thrown "
    "away - the server keeps it, and it is listed here. Nothing on this "
    "screen changes your records: if you want an earlier value back, type it "
    "in on the screen that record belongs to."
)


class ReplacedValuesDialog(PulseDialog):
    """Show the values syncing replaced, newest first."""

    def __init__(
        self,
        theme: ThemeManager,
        values: Sequence[ReplacedValue],
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme,
            title="Earlier versions kept on the server",
            subtitle=(
                f"{len(values)} earlier version is stored"
                if len(values) == 1
                else f"{len(values)} earlier versions are stored"
            )
            if values
            else "Nothing has been replaced",
            submit_text="Close",
            width=520,
            parent=parent,
        )
        # One button, because there is nothing here to cancel: the dialog
        # changes nothing, so "Cancel" and "Close" would mean the same thing.
        self._cancel.setVisible(False)

        self.body.addWidget(secondary(EXPLANATION, parent=self, wrap=True))

        if not values:
            self.body.addWidget(caption(NOTHING, parent=self, wrap=True))
            return

        for value in values:
            self.body.addWidget(self._entry(value))

    def _entry(self, value: ReplacedValue) -> QFrame:
        """One replaced value: what it was, whose it was, and what it said."""
        row = QFrame(self)
        row.setObjectName("SettingRow")
        layout = vbox(row, margins=self._theme.metrics.card_padding - 6, spacing=4)

        layout.addWidget(styled_label(value.what.upper(), "FieldLabel", parent=row))
        layout.addWidget(
            styled_label(value.describe(), "FieldHint", parent=row, wrap=True)
        )

        if value.was_a_deletion:
            # No payload at all. Saying "this record was deleted on that
            # computer" is the whole of what is known, and inventing a list
            # of fields for it would be inventing data.
            layout.addWidget(
                styled_label(
                    "That computer had deleted this record. The deletion was "
                    "the change that lost, so the record is still here.",
                    "FieldHint",
                    parent=row,
                    wrap=True,
                )
            )
            return row

        if not value.fields:
            # Not a deletion, and nothing to show either: every column the
            # record had was plumbing or blank. An entry with a heading and
            # nothing under it reads as a bug, so say what happened.
            layout.addWidget(
                styled_label(
                    "The record was replaced, but it held nothing this screen "
                    "can show you.",
                    "FieldHint",
                    parent=row,
                    wrap=True,
                )
            )
            return row

        for label, text in value.fields:
            layout.addWidget(
                styled_label(f"{label}: {text}", "InfoValue", parent=row, wrap=True)
            )
        return row
