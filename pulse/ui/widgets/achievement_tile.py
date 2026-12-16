"""One achievement, earned or not, with how far the records have got.

A locked achievement shows its rule and its progress rather than a padlock and
a question mark: a goal that cannot be aimed at is a surprise, not a goal. The
difference between earned and not is carried by the accent and the meter, not
by hiding anything.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFrame, QSizePolicy, QWidget

from pulse.services.achievement_service import AchievementCard, category
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import badge, caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.progress_meter import ProgressMeter


class AchievementTile(QFrame):
    """A card for one achievement in the collection."""

    def __init__(
        self,
        card: AchievementCard,
        theme: ThemeManager,
        *,
        animate: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._card = card
        self._theme = theme
        self.setObjectName("AchievementTile" if card.is_unlocked else "AchievementTileLocked")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        shelf = category(card.category)
        padding = theme.metrics.card_padding
        column = vbox(self, margins=(padding, padding - 2, padding, padding - 2), spacing=10)

        head = hbox(spacing=11)
        head.addWidget(
            IconTile(
                shelf.icon,
                theme,
                role="accent" if card.is_unlocked else "muted",
                parent=self,
            )
        )
        titles = vbox(spacing=2)
        titles.addWidget(styled_label(card.title, "RowTitle", parent=self))
        titles.addWidget(caption(shelf.label, parent=self))
        head.addLayout(titles, 1)
        head.addWidget(
            badge(
                "Earned" if card.is_unlocked else card.reward_display,
                variant="violet" if card.is_unlocked else "default",
                parent=self,
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        column.addLayout(head)

        column.addWidget(styled_label(card.description, "RowMeta", parent=self, wrap=True))

        self._meter = ProgressMeter(
            theme,
            thickness=6,
            accent_role="accent_fill" if card.is_unlocked else "muted",
            parent=self,
        )
        column.addWidget(self._meter)

        foot = hbox(spacing=10)
        foot.addWidget(styled_label(card.progress_display, "RowMeta", parent=self))
        foot.addStretch(1)
        if not card.is_unlocked:
            foot.addWidget(caption(f"{card.remaining} to go", parent=self))
        column.addLayout(foot)

        if animate:
            # Only for an achievement earned on this very read. The meter is
            # the timer's context, so a redraw that destroys this tile before
            # the animation starts cancels it rather than firing into a gap.
            QTimer.singleShot(80, self._meter, lambda: self._meter.animate_to(card.fraction))
        else:
            self._meter.set_fraction(card.fraction)

    @property
    def card(self) -> AchievementCard:
        return self._card

    @property
    def meter(self) -> ProgressMeter:
        return self._meter
