"""A confirmation dialog for actions that cannot be undone."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label


class _ConfirmDialog(PulseDialog):
    def __init__(
        self,
        theme: ThemeManager,
        *,
        title: str,
        question: str,
        confirm_text: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme, title=title, submit_text=confirm_text, width=400, parent=parent
        )
        self.body.addWidget(styled_label(question, "BodyText", parent=self, wrap=True))


def confirm(
    theme: ThemeManager,
    *,
    title: str,
    question: str,
    confirm_text: str = "Delete",
    parent: QWidget | None = None,
) -> bool:
    """Ask before doing something irreversible. ``True`` means go ahead."""
    dialog = _ConfirmDialog(
        theme, title=title, question=question, confirm_text=confirm_text, parent=parent
    )
    accepted = bool(dialog.exec())
    dialog.deleteLater()
    return accepted
