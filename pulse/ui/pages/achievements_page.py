"""Achievements: the level the records add up to, and what earned it.

The page renders what :class:`~pulse.services.xp_service.XPService` returns and
nothing else. It opens by bringing the ledger into line with the records, which
is why a database recorded before any of this existed shows its experience the
first time the page is opened rather than starting again from zero.

Every figure here is a count of something stored. There is no score, no
estimate of fitness and no projection: a level is arithmetic on awards that can
each be read back, which is why the rule book is printed on the page.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.core.datetime_utils import format_full_date, today as today_date
from pulse.core.logging_setup import get_logger
from pulse.services.registry import Services
from pulse.services.xp_service import (
    DAILY_SESSION_CAP,
    HISTORY_DAYS,
    XP_RULES,
    XPOverview,
    XPRule,
    level_title,
)
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.labels import (
    badge,
    caption,
    secondary,
    styled_label,
)
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.progress_meter import ProgressMeter
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)


class AchievementsPage(BasePage):
    """What the records have earned: experience, levels and when they came."""

    #: Something was written, so other pages should re-read.
    data_changed = Signal()

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        services: Services,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec, theme, parent=parent)
        self._services = services
        self._overview: XPOverview | None = None
        self._meter: ProgressMeter | None = None

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        """Bring the ledger up to date, then redraw from it."""
        result = self._services.xp.sync()
        if result.changed:
            self.data_changed.emit()
        self._overview = self._services.xp.overview(
            today=today_date(),
            week_start=self._services.settings.week_start(),
        )
        self._render(self._overview, reached=result.levels_reached)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        """The parts that never change, built once."""
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Progress",
                parent=self,
            )
        )
        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)
        self.add_stretch()

    @property
    def _host_box(self):
        return self._host.layout()

    # --------------------------------------------------------------- drawing

    def _render(self, overview: XPOverview, *, reached: tuple[int, ...] = ()) -> None:
        clear_layout(self._host_box)
        self._meter = None

        if overview.is_empty:
            self._host_box.addWidget(self._nothing_earned_yet())
            return

        if reached:
            self._host_box.addWidget(self._level_reached(max(reached)))
        self._host_box.addWidget(self._level_card(overview, animate=bool(reached)))
        self._host_box.addWidget(self._figures(overview))
        self._host_box.addWidget(self._history(overview))
        if overview.milestones:
            self._host_box.addWidget(self._milestones(overview))
        self._host_box.addWidget(self._rule_book())

    def _nothing_earned_yet(self) -> EmptyState:
        """Said before anything has been recorded, not as a locked teaser."""
        return EmptyState(
            "No experience yet",
            "Experience comes from what you record. Write down one session and "
            "this page fills in - there is nothing to unlock first.",
            theme=self._theme,
            icon_name="achievements",
            bullets=tuple(f"{rule.label}: {rule.award}" for rule in XP_RULES),
            action_text="Record an activity",
            on_action=lambda: self.navigate_requested.emit("activity"),
            parent=self._host,
        )

    def _level_reached(self, level: int) -> Card:
        """The one piece of news this page ever has."""
        card = Card(
            f"Level {level} reached",
            level_title(level),
            theme=self._theme,
            icon_name="achievements",
            variant="accent",
            parent=self._host,
        )
        card.add_widget(
            secondary(
                "Earned by what you recorded, not by how hard you went at it.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _level_card(self, overview: XPOverview, *, animate: bool) -> Card:
        standing = overview.standing
        card = Card(
            standing.title,
            f"Level {standing.level}",
            theme=self._theme,
            icon_name="achievements",
            parent=self._host,
        )
        card.set_action(badge(f"{standing.total_xp} XP", variant="violet", parent=card))

        row = hbox(spacing=14)
        row.addWidget(styled_label(str(standing.level), "DisplayText", parent=card))
        column = vbox(spacing=8)
        meter = ProgressMeter(self._theme, thickness=10, parent=card)
        self._meter = meter
        column.addWidget(meter)
        column.addWidget(
            secondary(
                f"{standing.into_level} of {standing.level_span} XP towards "
                f"{level_title(standing.level + 1)}",
                parent=card,
                wrap=True,
            )
        )
        column.addWidget(
            caption(
                f"{standing.remaining} XP to go. Nothing expires, and a day off costs nothing.",
                parent=card,
                wrap=True,
            )
        )
        row.addLayout(column, 1)
        card.add_layout(row)

        if animate:
            # The bar runs up only when a level was actually reached on this
            # read. Every other redraw shows the figure straight away.
            QTimer.singleShot(80, lambda: meter.animate_to(standing.fraction))
        else:
            meter.set_fraction(standing.fraction)
        return card

    def _figures(self, overview: XPOverview) -> QWidget:
        standing = overview.standing
        tiles = (
            StatTile(
                "Level",
                str(standing.level),
                hint=standing.title,
                theme=self._theme,
                icon_name="achievements",
                parent=self._host,
            ),
            StatTile(
                "Experience",
                str(standing.total_xp),
                unit="XP",
                hint="from every award on record",
                theme=self._theme,
                icon_name="analytics",
                parent=self._host,
            ),
            StatTile(
                "This week",
                str(overview.week_points),
                unit="XP",
                hint="earned since the week began",
                theme=self._theme,
                icon_name="schedule",
                parent=self._host,
            ),
            StatTile(
                "Today",
                str(overview.today_points),
                unit="XP",
                hint=f"a day's sessions are worth {DAILY_SESSION_CAP} at most",
                theme=self._theme,
                icon_name="activity",
                parent=self._host,
            ),
        )
        return build_responsive_grid(
            tiles, columns=4, min_item_width=190, gap=16, parent=self._host
        )

    def _history(self, overview: XPOverview) -> Card:
        card = Card(
            "Recent experience",
            f"The last {HISTORY_DAYS} days, and what earned them",
            theme=self._theme,
            icon_name="analytics",
            parent=self._host,
        )
        bars = SparkBars(self._theme, parent=card)
        bars.set_values(overview.daily)
        card.add_widget(bars)
        card.add_widget(
            caption(
                _history_caption(overview),
                parent=card,
                wrap=True,
            )
        )
        for entry in overview.entries:
            card.add_widget(
                InfoRow(
                    entry.label,
                    meta=_entry_meta(entry.detail, entry.when),
                    trailing=entry.points_display,
                    theme=self._theme,
                    parent=card,
                )
            )
        return card

    def _milestones(self, overview: XPOverview) -> Card:
        card = Card(
            "Levels reached",
            "The day each one arrived",
            theme=self._theme,
            icon_name="training",
            parent=self._host,
        )
        for milestone in overview.milestones:
            card.add_widget(
                InfoRow(
                    f"Level {milestone.level}",
                    meta=f"{level_title(milestone.level)} - {format_full_date(milestone.reached_on)}",
                    trailing=f"{milestone.total_xp} XP",
                    theme=self._theme,
                    parent=card,
                )
            )
        card.add_widget(
            caption(
                "A level reached stays reached. Removing a session later takes "
                "its experience back, but not the day it was earned on.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _rule_book(self) -> Card:
        """Every rule, printed. There is nothing else earning experience."""
        card = Card(
            "How experience works",
            "The whole rule book",
            theme=self._theme,
            icon_name="layers",
            parent=self._host,
        )
        totals = self._overview.rule_totals if self._overview is not None else ()
        earned = {total.rule.code: total.points for total in totals}
        for rule in XP_RULES:
            card.add_widget(self._rule_row(rule, earned.get(rule.code, 0), card))
        card.add_widget(
            caption(
                f"A day's sessions are worth {DAILY_SESSION_CAP} XP together at most, "
                "so the last award of a busy day can be smaller than the figure "
                "above. Training longer, or training hurt, earns nothing extra.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _rule_row(self, rule: XPRule, earned: int, parent: QWidget) -> QFrame:
        """One rule, with its sentence wrapped rather than squeezing the page.

        :class:`InfoRow` keeps its meta line on one line, which is right for a
        date or a duration and wrong for a sentence: the row would then demand
        the width of the sentence and the whole page with it.
        """
        row = QFrame(parent)
        row.setObjectName("ListRow")
        padding = max(9, self._theme.metrics.card_padding - 8)
        column = vbox(row, margins=(padding, padding - 2, padding, padding - 2), spacing=4)

        top = hbox(spacing=10)
        top.addWidget(styled_label(rule.label, "RowTitle", parent=row))
        top.addStretch(1)
        top.addWidget(badge(rule.award, parent=row))
        column.addLayout(top)
        column.addWidget(styled_label(rule.description, "RowMeta", parent=row, wrap=True))
        column.addWidget(caption(f"{earned} XP earned under this rule so far", parent=row))
        return row


# --------------------------------------------------------------------- helpers


def _entry_meta(detail: str, when: str) -> str:
    return f"{detail} - {when}" if detail else when


def _history_caption(overview: XPOverview) -> str:
    """One sentence saying what the bars above it hold."""
    total = sum(points for _day, points in overview.daily)
    active = sum(1 for _day, points in overview.daily if points)
    if not total:
        return (
            f"Nothing earned in the last {HISTORY_DAYS} days. "
            "Older experience is still counted in the total."
        )
    days = "day" if active == 1 else "days"
    return f"{total} XP across {active} {days} in the last {HISTORY_DAYS}."
