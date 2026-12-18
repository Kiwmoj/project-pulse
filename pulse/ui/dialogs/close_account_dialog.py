"""Closing an account on the server.

Asks for the password, because this is the one account action somebody else
sitting at an unlocked computer should not be able to do.

The wording tries hard to be exact about what goes and what stays, because the
two are easy to confuse and the mistake is expensive in one direction. What
goes is the copy on the server. What stays is every record on this computer -
closing an account is withdrawing from the server, not deleting a training
history.
"""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QLineEdit, QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label


class CloseAccountDialog(PulseDialog):
    """Confirm closing the account, with the password."""

    def __init__(
        self, theme: ThemeManager, *, email: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(
            theme,
            title="Close your PULSE account",
            subtitle=f"The account for {email}.",
            submit_text="Close the account",
            width=450,
            parent=parent,
        )
        self.password = ""
        self.erase = True

        self.body.addWidget(
            styled_label(
                "Everything you have recorded stays on this computer. Nothing "
                "in PULSE here is deleted, and you can carry on using it "
                "exactly as before - without an account, as it works out of "
                "the box.",
                "FieldHint",
                parent=self,
                wrap=True,
            )
        )
        self.body.addWidget(
            styled_label(
                "What is closed is the account on the server, and the copy of "
                "your records it holds. You will not be able to sign in on "
                "another computer afterwards.",
                "FieldHint",
                parent=self,
                wrap=True,
            )
        )

        self._erase_box = QCheckBox(
            "Also erase the copy of my records on the server", self
        )
        self._erase_box.setChecked(True)
        self.body.addWidget(self._erase_box)

        self._password = QLineEdit(self)
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self.body.addWidget(
            FormField(
                "Your password",
                self._password,
                hint="Asked for so that somebody else at this computer cannot.",
                parent=self,
            )
        )

    def validate(self) -> list[str]:
        if not self._password.text():
            return ["Enter your password to confirm."]
        return []

    def _try_accept(self) -> None:
        problems = self.validate()
        if problems:
            self.show_message(problems[0])
            return
        self.password = self._password.text()
        self.erase = self._erase_box.isChecked()
        self.accept()
