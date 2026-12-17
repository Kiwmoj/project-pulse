"""What PULSE sends about itself, shown before it sends anything.

This dialog is the reason the reporting switch can default to on. Automatic
means the student does not press send each time; it does not mean they were
never told. Until this has been shown and answered, TelemetryService.record
drops everything, so there is no window where PULSE is collecting because a
dialog has not appeared yet.

The wording is deliberately specific. "We collect anonymous usage data to
improve your experience" tells a reader nothing and is how consent notices
came to be ignored. This one lists what goes, what never goes, and what to
press to stop it.
"""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label

SENT = (
    "Which screens you open, and how long they take to draw",
    "How many records you have, as counts - 42 activities, 9 plans",
    "Errors and crashes: the kind of error and the screen it happened on",
    "Your PULSE version, your operating system, and a random id for this copy",
)

NEVER_SENT = (
    "Anything you have written: journal entries, notes, session titles",
    "Your name, your email address, or your school",
    "Your training records themselves, or anything in your timetable",
    "Anything at all if you turn this off",
)


class ReportingNotice(PulseDialog):
    """Tell the student what is reported, and let them decide."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(
            theme,
            title="Helping PULSE get better",
            subtitle=(
                "PULSE can send a short report about how the application itself "
                "is behaving, so the people building it find out when it breaks. "
                "Here is exactly what that means."
            ),
            submit_text="Yes, send reports",
            width=480,
            parent=parent,
        )
        self.enabled = True

        self.body.addWidget(
            styled_label("WHAT IS SENT", "FieldLabel", parent=self)
        )
        for line in SENT:
            self.body.addWidget(
                styled_label(f"•  {line}", "FieldHint", parent=self, wrap=True)
            )

        self.body.addSpacing(6)
        self.body.addWidget(
            styled_label("WHAT IS NEVER SENT", "FieldLabel", parent=self)
        )
        for line in NEVER_SENT:
            self.body.addWidget(
                styled_label(f"•  {line}", "FieldHint", parent=self, wrap=True)
            )

        self.body.addSpacing(6)
        self.body.addWidget(
            styled_label(
                "Reports go only to the PULSE server set up in Settings, never "
                "to anybody else, and they are never sold or shared. You can "
                "change this whenever you like in Settings, where you can also "
                "erase everything this copy of PULSE has ever sent.",
                "FieldHint",
                parent=self,
                wrap=True,
            )
        )

        # The refusal is a button of equal weight, not a greyed-out link. A
        # choice where one option is hard to find is not a choice.
        decline = QPushButton("No, send nothing", self._footer)
        decline.setObjectName("GhostButton")
        decline.clicked.connect(self._declined)
        self._footer.layout().insertWidget(1, decline)

    def _declined(self) -> None:
        self.enabled = False
        self.accept()
