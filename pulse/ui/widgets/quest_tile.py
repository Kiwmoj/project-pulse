"""One quest, with what it asks and every answer the student can give.

A suggestion carries Accept and "Not for me" with equal weight, because a
challenge nobody can refuse is not a challenge, it is an instruction. One
taken on carries its progress, Edit and Remove; one that ran out offers to be
taken on again; a finished one carries the day it was finished and nothing to
press.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QWidget

from pulse.core.datetime_utils import format_short_date
from pulse.services.quest_service import QuestCard
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import badge, caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.progress_meter import ProgressMeter


class QuestTile(QFrame):
    """A card for one quest, in whichever state it is in."""

    #: The student's answer to a suggestion.
    accepted = Signal(int)
    declined = Signal(int)
    #: A step marked off on a quest Pulse cannot count.
    step_logged = Signal(int)
    #: Changing or taking a quest off the board, and taking one on again.
    edit_requested = Signal(int)
    remove_requested = Signal(int)
    restarted = Signal(int)

    def __init__(
        self,
        card: QuestCard,
        theme: ThemeManager,
        *,
        animate: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._card = card
        self._theme = theme
        self.setObjectName(
            "QuestTileDone"
            if card.is_complete
            else "QuestTileOffer"
            if card.is_offered
            else "QuestTile"
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        padding = theme.metrics.card_padding
        column = vbox(self, margins=(padding, padding - 2, padding, padding - 2), spacing=10)
        column.addLayout(self._head())
        if card.quest.detail:
            column.addWidget(styled_label(card.quest.detail, "RowMeta", parent=self, wrap=True))

        if not card.is_offered:
            self._meter = ProgressMeter(
                theme,
                thickness=6,
                accent_role="accent_fill" if not card.has_ended else "muted",
                parent=self,
            )
            column.addWidget(self._meter)
            column.addLayout(self._progress_line())
            if animate:
                # The meter is the timer's context, so a redraw that destroys
                # this tile first cancels the animation.
                QTimer.singleShot(
                    80, self._meter, lambda: self._meter.animate_to(card.fraction)
                )
            else:
                self._meter.set_fraction(card.fraction)
        else:
            self._meter = None
            column.addWidget(caption(card.counted_from, parent=self))

        buttons = self._buttons()
        if buttons is not None:
            column.addLayout(buttons)

    # ------------------------------------------------------------------ parts

    def _head(self):
        card = self._card
        head = hbox(spacing=11)
        head.addWidget(
            IconTile(
                "achievements" if card.is_complete else "target",
                self._theme,
                role="accent" if not card.has_ended else "muted",
                parent=self,
            )
        )
        titles = vbox(spacing=2)
        titles.addWidget(styled_label(card.title, "RowTitle", parent=self))
        titles.addWidget(caption(self._window_caption(), parent=self))
        head.addLayout(titles, 1)
        head.addWidget(
            badge(card.reward_display, variant=self._badge_variant(), parent=self),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        return head

    def _window_caption(self) -> str:
        card = self._card
        if card.is_complete:
            return "Finished"
        if card.is_offered:
            return "Suggested"
        return card.window_display

    def _badge_variant(self) -> str:
        if self._card.is_complete:
            return "violet"
        return "default" if self._card.has_ended else "accent"

    def _progress_line(self):
        card = self._card
        line = hbox(spacing=10)
        line.addWidget(styled_label(card.progress_display, "RowMeta", parent=self))
        line.addStretch(1)
        if card.is_complete:
            line.addWidget(caption("Done", parent=self))
        elif card.has_ended:
            line.addWidget(caption("Not finished in time", parent=self))
        else:
            line.addWidget(caption(f"{card.remaining} to go", parent=self))
        return line

    def _buttons(self):
        card = self._card
        quest_id = card.id
        if quest_id is None or card.is_complete:  # pragma: no cover - stored rows
            return None

        row = hbox(spacing=8)
        if card.is_offered:
            row.addWidget(self._button("Accept", "primary", lambda: self.accepted.emit(quest_id)))
            row.addWidget(
                self._button("Not for me", "ghost", lambda: self.declined.emit(quest_id))
            )
            row.addStretch(1)
            return row

        if card.has_ended:
            row.addWidget(
                self._button("Take it on again", "primary", lambda: self.restarted.emit(quest_id))
            )
        elif card.can_log:
            row.addWidget(
                self._button("Mark a step", "primary", lambda: self.step_logged.emit(quest_id))
            )
        row.addStretch(1)
        row.addWidget(self._button("Edit", "ghost", lambda: self.edit_requested.emit(quest_id)))
        row.addWidget(
            self._button("Remove", "ghost", lambda: self.remove_requested.emit(quest_id))
        )
        return row

    def _button(self, text: str, variant: str, handler) -> QPushButton:
        button = QPushButton(text, self)
        button.setObjectName("PrimaryButton" if variant == "primary" else "GhostButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    # ----------------------------------------------------------------- access

    @property
    def card(self) -> QuestCard:
        return self._card

    @property
    def meter(self) -> ProgressMeter | None:
        return self._meter

    @property
    def steps_caption(self) -> str:
        """The last step recorded, for a quest marked off by hand."""
        steps = self._card.steps
        if not steps:
            return "No steps yet"
        return f"Last step {format_short_date(steps[-1].recorded_on)}"
