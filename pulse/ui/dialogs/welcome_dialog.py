"""The first thing PULSE shows a new student.

An account is offered here rather than hidden in Settings, because a feature
nobody finds is a feature nobody has. What it is *not* is a gate.

The third button is the point. "Continue without an account" sits beside the
other two at the same weight, in the same style, with no "skip" or "maybe
later" framing to make it feel like the lesser choice - because it is not the
lesser choice. PULSE is complete without an account: every page, every record,
every chart. What an account adds is a copy on a server so a second computer
can find your work, and that is all it adds.

Shown once. Whatever the student picks, PULSE remembers that it asked and does
not ask again; an application that offers the same thing every launch is one
that has not listened. Settings has all three actions permanently.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label

#: What the student chose.
CREATE = "create"
SIGN_IN = "sign_in"
WITHOUT = "without"


class WelcomeDialog(PulseDialog):
    """Offer an account on first run, without requiring one."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(
            theme,
            title="Welcome to PULSE",
            subtitle=(
                "Training, study and recovery, in one place, on your own "
                "computer."
            ),
            submit_text="Create an account",
            width=500,
            parent=parent,
        )
        self.choice = WITHOUT

        self.body.addWidget(
            styled_label(
                "Everything in PULSE works right now, with no account at all. "
                "Your records are kept in a file on this computer and they "
                "stay there.",
                "FieldHint",
                parent=self,
                wrap=True,
            )
        )
        self.body.addSpacing(4)
        self.body.addWidget(
            styled_label("WHAT AN ACCOUNT ADDS", "FieldLabel", parent=self)
        )
        for line in (
            "Your work appears on a second computer - school and home.",
            "A copy is kept on a PULSE server, so a lost laptop is not a lost year.",
        ):
            self.body.addWidget(
                styled_label(f"•  {line}", "FieldHint", parent=self, wrap=True)
            )

        self.body.addSpacing(4)
        self.body.addWidget(
            styled_label("WHAT IT DOES NOT CHANGE", "FieldLabel", parent=self)
        )
        for line in (
            "Nothing is locked behind it. Every page works either way.",
            "Nothing is shared with other students, ever.",
            "You can sign out at any time, and nothing is removed from here.",
        ):
            self.body.addWidget(
                styled_label(f"•  {line}", "FieldHint", parent=self, wrap=True)
            )

        self.body.addSpacing(6)
        self.body.addWidget(
            styled_label(
                "You will need the address of a PULSE server, which is not "
                "something PULSE provides - somebody runs it, perhaps you. If "
                "that means nothing to you yet, carry on without one; it can "
                "be set up later in Settings and nothing is lost by waiting.",
                "FieldHint",
                parent=self,
                wrap=True,
            )
        )

        # Three choices, three buttons, one row. "Without an account" is not a
        # link in small text at the bottom: a choice that is hard to find is
        # not a choice.
        sign_in = QPushButton("I already have one", self._footer)
        sign_in.setObjectName("GhostButton")
        sign_in.setCursor(Qt.CursorShape.PointingHandCursor)
        sign_in.clicked.connect(self._chose_sign_in)

        without = QPushButton("Continue without an account", self._footer)
        without.setObjectName("GhostButton")
        without.setCursor(Qt.CursorShape.PointingHandCursor)
        without.clicked.connect(self._chose_without)

        layout = self._footer.layout()
        layout.insertWidget(1, without)
        layout.insertWidget(2, sign_in)
        self._submit.setCursor(Qt.CursorShape.PointingHandCursor)
        # "Continue without an account" already is the cancel button, said
        # properly. Keeping both would offer the same thing twice.
        self._cancel.setVisible(False)

    # Escape, and the close button, mean "not now" rather than nothing: the
    # student has still been asked, and should not be asked again next launch.
    def reject(self) -> None:
        self.choice = WITHOUT
        super().reject()

    def _chose_sign_in(self) -> None:
        self.choice = SIGN_IN
        self.accept()

    def _chose_without(self) -> None:
        self.choice = WITHOUT
        self.accept()

    def _try_accept(self) -> None:
        self.choice = CREATE
        self.accept()
