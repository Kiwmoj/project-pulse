"""A suggested activity, with the reasoning that produced it."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.services.catalog import activity_type
from pulse.services.recommendation_service import Suggestion
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


class SuggestionCard(QFrame):
    """One recommendation from the scheduling engine.

    The reason line is not decoration: it is the sentence the engine produced
    from the student's own timetable and history, and it is always shown, so a
    suggestion can be judged rather than just obeyed.
    """

    #: The student chose to record this suggestion. Carries the
    #: :class:`~pulse.services.recommendation_service.Suggestion`.
    accepted = Signal(object)

    def __init__(
        self,
        suggestion: Suggestion,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.suggestion = suggestion
        self.setObjectName("SuggestionCard")

        info = activity_type(suggestion.activity_type)
        padding = theme.metrics.card_padding - 4
        layout = hbox(self, margins=padding, spacing=12)

        layout.addWidget(
            IconTile(info.icon, theme, role=info.color_role, parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        text = vbox(spacing=4)
        heading = hbox(spacing=8)
        heading.addWidget(styled_label(suggestion.title, "SuggestionTitle", parent=self))
        heading.addStretch(1)
        text.addLayout(heading)

        detail = hbox(spacing=8)
        detail.addWidget(styled_label(suggestion.duration_label, "SuggestionWindow", parent=self))
        window = suggestion.window_label
        if window:
            detail.addWidget(styled_label(window, "SuggestionWindow", parent=self))
        detail.addStretch(1)
        text.addLayout(detail)

        text.addWidget(
            styled_label(suggestion.reason, "SuggestionReason", parent=self, wrap=True)
        )
        layout.addLayout(text, 1)

        if suggestion.actionable:
            record = QPushButton("Record this", self)
            record.setObjectName("GhostButton")
            record.setCursor(Qt.CursorShape.PointingHandCursor)
            record.setToolTip("Open the activity form filled in from this suggestion")
            record.clicked.connect(lambda: self.accepted.emit(suggestion))
            layout.addWidget(record, 0, Qt.AlignmentFlag.AlignVCenter)

        sync_height_for_width(self)
