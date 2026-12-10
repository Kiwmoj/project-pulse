"""Form fields: a label, a control, a hint and an error line.

Validation is shown where the problem is. A field marks itself invalid and
says why, rather than the dialog reporting a single message for a form with
several empty boxes.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QFrame, QWidget

from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import sync_height_for_width, vbox


class FormField(QFrame):
    """One labelled control, with room for a hint and an error."""

    def __init__(
        self,
        label: str,
        control: QWidget,
        *,
        hint: str = "",
        validator: Callable[[], str | None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.control = control
        self._validator = validator
        self._default_object_name = control.objectName()

        layout = vbox(self, margins=0, spacing=5)
        layout.addWidget(styled_label(label.upper(), "FieldLabel", parent=self))
        layout.addWidget(control)

        self._hint = styled_label(hint, "FieldHint", parent=self, wrap=True)
        self._hint.setVisible(bool(hint))
        layout.addWidget(self._hint)

        self._error = styled_label("", "FieldError", parent=self, wrap=True)
        self._error.setVisible(False)
        layout.addWidget(self._error)

        sync_height_for_width(self)

    # ------------------------------------------------------------ validation

    def validate(self) -> str | None:
        """Run the validator, showing or clearing the error. Returns it."""
        problem = self._validator() if self._validator is not None else None
        self.set_error(problem or "")
        return problem

    def set_hint(self, text: str) -> None:
        """Replace the hint under the control, hiding it when empty.

        A hint that depends on the control's own value - what a chosen option
        will actually do - has to be rewritten as the value changes, which is
        why it is not fixed at construction.
        """
        self._hint.setText(text)
        self._hint.setVisible(bool(text) and not self._error.isVisible())

    def set_error(self, text: str) -> None:
        self._error.setText(text)
        self._error.setVisible(bool(text))
        self._hint.setVisible(not text and bool(self._hint.text()))
        self.control.setObjectName("FieldInvalid" if text else self._default_object_name)
        self._repolish()

    def clear_error(self) -> None:
        self.set_error("")

    def _repolish(self) -> None:
        style = self.control.style()
        style.unpolish(self.control)
        style.polish(self.control)
