"""Telling whoever builds PULSE what is wrong with it.

Separate from the automatic reports on purpose, and not gated on them. A
student who has switched reporting off has not asked to be unable to report a
bug; they have asked not to be measured. This is the other thing: something
they typed, read, and chose to send.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.work import Worker

MAX_MESSAGE = 4000

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Something is broken", "bug"),
    ("Something confused me", "confusing"),
    ("An idea", "idea"),
    ("Something I liked", "praise"),
    ("Something else", "other"),
)


class FeedbackDialog(PulseDialog):
    """Write something and send it to the PULSE server."""

    def __init__(
        self,
        theme: ThemeManager,
        telemetry,
        client,
        *,
        token: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme,
            title="Tell us about PULSE",
            subtitle=(
                "This goes to whoever runs your PULSE server. Write as much or "
                "as little as you like."
            ),
            submit_text="Send",
            width=470,
            parent=parent,
        )
        # Named _text, not _message: PulseDialog already owns a _message, the
        # label that shows a problem beside the footer. Shadowing it made
        # every error report crash on the attempt to display it.
        self._telemetry = telemetry
        self._client = client
        self._token = token
        self._worker = Worker(self)
        self.sent = False

        self._category = QComboBox(self)
        for label, value in CATEGORIES:
            self._category.addItem(label, value)
        self.body.addWidget(FormField("What is this about", self._category, parent=self))

        self._text = QPlainTextEdit(self)
        self._text.setPlaceholderText(
            "What happened, and what you expected instead."
        )
        self._text.setMinimumHeight(130)
        self.body.addWidget(
            FormField(
                "Your message",
                self._text,
                hint=f"Up to {MAX_MESSAGE:,} characters.",
                parent=self,
            )
        )

        self._contact = QLineEdit(self)
        self._contact.setPlaceholderText("Leave blank if you would rather not")
        self.body.addWidget(
            FormField(
                "An email address, if you want a reply",
                self._contact,
                hint=(
                    "Optional. Without it this message cannot be traced back "
                    "to you, and nobody can write back either."
                ),
                parent=self,
            )
        )

        self._note = styled_label(
            "PULSE also sends your version and operating system with this, so "
            "a bug can be reproduced. Nothing you have written elsewhere in "
            "PULSE is attached.",
            "FieldHint",
            parent=self,
            wrap=True,
        )
        self.body.addWidget(self._note)

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        text = self._text.toPlainText().strip()
        if not text:
            return ["Write something first."]
        if len(text) > MAX_MESSAGE:
            return [f"That is longer than {MAX_MESSAGE:,} characters."]
        contact = self._contact.text().strip()
        if contact and "@" not in contact:
            return ["That email address does not look right, or leave it blank."]
        return []

    # -------------------------------------------------------------- submit

    def _try_accept(self) -> None:
        problems = self.validate()
        if problems:
            self.show_message(problems[0])
            return
        if self._worker.busy:
            return

        self._submit.setEnabled(False)
        self._submit.setText("Sending…")
        message = self._text.toPlainText().strip()
        category = self._category.currentData()
        contact = self._contact.text().strip() or None

        self._worker.run(
            lambda: self._telemetry.send_feedback(
                self._client,
                message=message,
                category=category,
                contact=contact,
                token=self._token,
            ),
            on_done=self._sent,
            on_failed=self._failed,
        )

    def _sent(self, _answer: dict[str, Any]) -> None:
        self.sent = True
        self.accept()

    def _failed(self, error: Exception) -> None:
        self._submit.setEnabled(True)
        self._submit.setText("Send")
        self.show_message(
            getattr(error, "message", str(error))
            + " Your message has not been sent; the text is still here."
        )
