"""One assessment: the countdown, the revision behind it, and what can be done.

The tile says what is coming and how much study has gone towards it. It never
says a student is behind, because "behind" would need a plan Pulse invented;
the only target here is the one they set themselves.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QWidget

from pulse.services.exam_service import ExamCard
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import badge, caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.progress_meter import ProgressMeter

_ICONS = {
    "exam": "clipboard-check",
    "test": "clipboard-check",
    "coursework": "book",
    "homework": "book",
}


class ExamTile(QFrame):
    """A card for one examination, test or piece of work due."""

    edit_requested = Signal(int)
    done_requested = Signal(int)
    remove_requested = Signal(int)
    #: Start a focus session for this subject.
    study_requested = Signal(str)

    def __init__(
        self,
        card: ExamCard,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._card = card
        self._theme = theme
        self.setObjectName(
            "ExamTileDone" if card.is_done or card.is_past else "ExamTile"
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        padding = theme.metrics.card_padding
        column = vbox(self, margins=(padding, padding - 2, padding, padding - 2), spacing=10)

        head = hbox(spacing=11)
        head.addWidget(
            IconTile(
                _ICONS.get(card.assessment.kind, "clipboard-check"),
                theme,
                role="accent" if not (card.is_done or card.is_past) else "muted",
                parent=self,
            )
        )
        titles = vbox(spacing=2)
        titles.addWidget(styled_label(card.title, "RowTitle", parent=self))
        subject = card.assessment.subject
        titles.addWidget(
            caption(f"{card.kind_label} - {card.when}" if not subject
                    else f"{card.kind_label} - {subject} - {card.when}", parent=self)
        )
        head.addLayout(titles, 1)
        head.addWidget(
            badge(
                card.countdown,
                variant="violet" if card.is_today else "accent" if not card.is_past else "default",
                parent=self,
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        column.addLayout(head)

        if card.assessment.notes:
            column.addWidget(
                styled_label(card.assessment.notes, "RowMeta", parent=self, wrap=True)
            )

        if card.has_target:
            self._meter = ProgressMeter(theme, thickness=6, parent=self)
            self._meter.set_fraction(card.fraction)
            column.addWidget(self._meter)
        else:
            self._meter = None
        column.addWidget(styled_label(card.revision_display, "RowMeta", parent=self, wrap=True))
        note = card.per_day_note
        if note:
            column.addWidget(caption(note, parent=self, wrap=True))

        buttons = self._buttons()
        if buttons is not None:
            column.addLayout(buttons)

    def _buttons(self):
        card = self._card
        identifier = card.id
        if identifier is None:  # pragma: no cover - stored rows carry an id
            return None
        row = hbox(spacing=8)
        subject = card.assessment.subject
        if subject and not card.is_done:
            row.addWidget(
                self._button(
                    "Study for this",
                    "primary",
                    lambda: self.study_requested.emit(subject),
                )
            )
        if not card.is_done:
            row.addWidget(
                self._button("Mark done", "ghost", lambda: self.done_requested.emit(identifier))
            )
        row.addStretch(1)
        row.addWidget(
            self._button("Edit", "ghost", lambda: self.edit_requested.emit(identifier))
        )
        row.addWidget(
            self._button("Remove", "ghost", lambda: self.remove_requested.emit(identifier))
        )
        return row

    def _button(self, text: str, variant: str, handler) -> QPushButton:
        button = QPushButton(text, self)
        button.setObjectName("PrimaryButton" if variant == "primary" else "GhostButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    @property
    def card(self) -> ExamCard:
        return self._card

    @property
    def meter(self) -> ProgressMeter | None:
        return self._meter
