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

from datetime import date
from typing import Final

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_full_date, format_short_date, today as today_date
from pulse.core.logging_setup import get_logger
from pulse.services.achievement_service import Collection, CollectionFilter
from pulse.services.quest_service import MANUAL, QuestBoard, QuestCard, unit_for
from pulse.services.registry import Services
from pulse.services.xp_service import (
    DAILY_SESSION_CAP,
    HISTORY_DAYS,
    XP_RULES,
    XPOverview,
    XPRule,
    level_title,
)
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.quest_dialog import QuestDialog, QuestStepDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.achievement_tile import AchievementTile
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.chip import FilterChip
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import (
    badge,
    caption,
    secondary,
    styled_label,
)
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.progress_meter import ProgressMeter
from pulse.ui.widgets.quest_tile import QuestTile
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)


#: The sections this page holds. Progress is the one it opens on.
PROGRESS: Final[str] = "progress"
COLLECTION: Final[str] = "collection"
QUESTS: Final[str] = "quests"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Progress", PROGRESS),
    ("Collection", COLLECTION),
    ("Quests", QUESTS),
)
SECTIONS: Final[frozenset[str]] = frozenset({PROGRESS, COLLECTION, QUESTS})

#: How wide an achievement card wants to be before the grid adds a column.
_TILE_WIDTH: Final[int] = 300
#: A quest card carries buttons, so it asks for a little more room.
_QUEST_WIDTH: Final[int] = 340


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
        self._collection: Collection | None = None
        self._meter: ProgressMeter | None = None
        self._section: str = PROGRESS
        self._collection_filter = CollectionFilter()
        self._board: QuestBoard | None = None
        #: Finished on this very read, so their meters run up once.
        self._just_finished: frozenset[int] = frozenset()
        #: Earned on this very read, so their meters run up once.
        self._just_earned: frozenset[str] = frozenset()

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        # Always, unlike the other pages: opening this page is what reviews
        # the records and unlocks what they have earned, and what was just
        # earned is announced on that visit only. Skipping the re-read would
        # leave yesterday's news on the screen.
        self.reload()

    def reload(self) -> None:
        """Bring the ledger and the collection up to date, then redraw.

        Both are worked out from the records, so this is the whole update:
        the sessions are counted, what they have earned is unlocked, and the
        page prints the result.
        """
        day = today_date()
        synced = self._services.xp.sync()
        finished = self._services.quests.review(today=day)
        self._services.quests.suggest()
        earned = self._services.achievements.review(today=day)
        if synced.changed or earned.changed or finished.changed:
            self.data_changed.emit()

        self._just_finished = frozenset(
            quest.id for quest in finished.completed if quest.id is not None
        )

        self._just_earned = frozenset(record.code for record in earned.unlocked)
        self._overview = self._services.xp.overview(
            today=day,
            week_start=self._services.settings.week_start(),
        )
        self._collection = self._services.achievements.collection(self._collection_filter)
        self._board = self._services.quests.board(today=day)
        self._render_progress(
            self._overview,
            reached=synced.levels_reached + earned.levels_reached + finished.levels_reached,
            earned=earned.unlocked,
        )
        self._render_collection(self._collection)
        self._render_quests(self._board)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        """The parts that never change, built once."""
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Progress",
                shell=self._spec,
                parent=self,
            )
        )
        sections = SegmentedControl(SECTION_CHOICES, current=self._section, parent=self)
        sections.changed.connect(self._on_section)
        chooser = hbox(spacing=10)
        chooser.addWidget(sections)
        chooser.addStretch(1)
        self.add_layout(chooser)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)

        self._collection_host = QFrame(self)
        vbox(self._collection_host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._collection_host)
        self._collection_host.setVisible(False)

        self._quest_host = QFrame(self)
        vbox(self._quest_host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._quest_host)
        self._quest_host.setVisible(False)
        self.add_stretch()

    @property
    def _host_box(self):
        return self._host.layout()

    @property
    def _collection_box(self):
        return self._collection_host.layout()

    @property
    def _quest_box(self):
        return self._quest_host.layout()

    def _on_section(self, key: str) -> None:
        if key not in SECTIONS:  # pragma: no cover - the control offers no others
            return
        self._section = key
        self._host.setVisible(key == PROGRESS)
        self._collection_host.setVisible(key == COLLECTION)
        self._quest_host.setVisible(key == QUESTS)

    # --------------------------------------------------------------- drawing

    def _render_progress(
        self,
        overview: XPOverview,
        *,
        reached: tuple[int, ...] = (),
        earned: tuple = (),
    ) -> None:
        clear_layout(self._host_box)
        self._meter = None

        if overview.is_empty:
            self._host_box.addWidget(self._nothing_earned_yet())
            return

        if earned:
            self._host_box.addWidget(self._just_earned_card(earned))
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
            # read. Every other redraw shows the figure straight away. The
            # meter is the timer's context, so a redraw that destroys it
            # before the animation starts cancels it.
            QTimer.singleShot(80, meter, lambda: meter.animate_to(standing.fraction))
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

    # ------------------------------------------------------------ collection

    def _render_collection(self, collection: Collection) -> None:
        clear_layout(self._collection_box)

        if collection.total == 0:  # pragma: no cover - the catalogue is in code
            self._collection_box.addWidget(
                EmptyState(
                    "No achievements defined",
                    "This build carries no achievement catalogue.",
                    theme=self._theme,
                    icon_name="achievements",
                    parent=self._collection_host,
                )
            )
            return

        self._collection_box.addWidget(self._collection_summary(collection))
        self._collection_box.addWidget(self._collection_filters(collection))
        if not collection.cards:
            self._collection_box.addWidget(
                EmptyState(
                    "Nothing on this shelf yet",
                    "No achievement matches the filters above. Clear them to see "
                    "the whole collection.",
                    theme=self._theme,
                    icon_name="filter",
                    compact=True,
                    action_text="Clear filters",
                    on_action=self._on_clear_filters,
                    parent=self._collection_host,
                )
            )
            return

        tiles = [
            AchievementTile(
                card,
                self._theme,
                animate=card.code in self._just_earned,
                parent=self._collection_host,
            )
            for card in collection.cards
        ]
        self._collection_box.addWidget(
            build_responsive_grid(
                tiles,
                columns=3,
                min_item_width=_TILE_WIDTH,
                gap=16,
                parent=self._collection_host,
            )
        )

    # ---------------------------------------------------------------- quests

    def _render_quests(self, board: QuestBoard) -> None:
        clear_layout(self._quest_box)
        self._quest_box.addWidget(self._quest_summary(board))

        if board.active:
            self._quest_box.addWidget(
                SectionHeader(
                    "On the go",
                    hint="Counted from the day you took it on",
                    parent=self._quest_host,
                )
            )
            self._quest_box.addWidget(self._quest_grid(board.active))

        if board.suggested:
            self._quest_box.addWidget(
                SectionHeader(
                    "Suggested",
                    hint="Take one on, or turn it down for good",
                    parent=self._quest_host,
                )
            )
            self._quest_box.addWidget(self._quest_grid(board.suggested))

        if board.ended:
            self._quest_box.addWidget(
                SectionHeader(
                    "Ran out of time",
                    hint="Not a failure - take it on again whenever you like",
                    parent=self._quest_host,
                )
            )
            self._quest_box.addWidget(self._quest_grid(board.ended))

        if board.completed:
            self._quest_box.addWidget(
                SectionHeader("Finished", parent=self._quest_host)
            )
            self._quest_box.addWidget(self._finished_quests(board.completed))

        if not board.active and not board.suggested:
            self._quest_box.addWidget(
                EmptyState(
                    "No quests on the go",
                    "A quest is a challenge you choose. Write one of your own, "
                    "or take on a suggestion - nothing here is compulsory, and "
                    "turning one down costs nothing.",
                    theme=self._theme,
                    icon_name="target",
                    compact=bool(board.completed),
                    action_text="Set yourself a quest",
                    on_action=self._new_quest,
                    parent=self._quest_host,
                )
            )

    def _quest_summary(self, board: QuestBoard) -> Card:
        card = Card(
            "Personal quests",
            board.summary,
            theme=self._theme,
            icon_name="target",
            parent=self._quest_host,
        )
        new_quest = QPushButton("New quest", card)
        new_quest.setObjectName("PrimaryButton")
        new_quest.clicked.connect(self._new_quest)
        card.set_action(new_quest)
        card.add_widget(
            secondary(
                "Every quest is optional, every suggestion can be turned down, "
                "and a quest that runs out of time takes nothing away.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _quest_grid(self, cards: tuple[QuestCard, ...]) -> QWidget:
        tiles = []
        for card in cards:
            tile = QuestTile(
                card,
                self._theme,
                animate=card.id in self._just_finished,
                parent=self._quest_host,
            )
            tile.accepted.connect(self._accept_quest)
            tile.declined.connect(self._decline_quest)
            tile.step_logged.connect(self._log_step)
            tile.edit_requested.connect(self._edit_quest)
            tile.remove_requested.connect(self._remove_quest)
            tile.restarted.connect(self._restart_quest)
            tiles.append(tile)
        return build_responsive_grid(
            tiles,
            columns=2,
            min_item_width=_QUEST_WIDTH,
            gap=16,
            parent=self._quest_host,
        )

    def _finished_quests(self, cards: tuple[QuestCard, ...]) -> Card:
        card = Card(
            "What you have seen through",
            f"{len(cards)} finished",
            theme=self._theme,
            icon_name="check-circle",
            parent=self._quest_host,
        )
        for entry in cards:
            card.add_widget(
                InfoRow(
                    entry.title,
                    meta=_finished_meta(entry),
                    theme=self._theme,
                    icon_name="check",
                    trailing_badge=entry.reward_display if entry.quest.xp_reward else None,
                    badge_variant="violet",
                    parent=card,
                )
            )
        return card

    # --------------------------------------------------------- quest actions

    def _new_quest(self) -> None:
        day = today_date()
        dialog = QuestDialog(self._theme, today=day, parent=self.window())
        if not dialog.exec():
            return
        self._services.quests.create(dialog.result_quest(), today=day)
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _edit_quest(self, quest_id: int) -> None:
        quest = self._services.data.quests.get(quest_id)
        if quest is None:  # pragma: no cover - the tile was built from a row
            return
        dialog = QuestDialog(
            self._theme, quest=quest, today=today_date(), parent=self.window()
        )
        if not dialog.exec():
            return
        self._services.quests.update(dialog.result_quest())
        dialog.deleteLater()
        self.reload()

    def _accept_quest(self, quest_id: int) -> None:
        self._services.quests.accept(quest_id, today=today_date())
        self.reload()

    def _decline_quest(self, quest_id: int) -> None:
        """Turned down for good, with no second asking and no penalty."""
        self._services.quests.decline(quest_id)
        self.reload()

    def _restart_quest(self, quest_id: int) -> None:
        self._services.quests.restart(quest_id, today=today_date())
        self.reload()

    def _log_step(self, quest_id: int) -> None:
        quest = self._services.data.quests.get(quest_id)
        if quest is None or quest.metric != MANUAL:  # pragma: no cover - guarded
            return
        dialog = QuestStepDialog(
            self._theme, quest=quest, today=today_date(), parent=self.window()
        )
        if not dialog.exec():
            return
        self._services.quests.log_step(quest_id, day=dialog.day, note=dialog.note)
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _remove_quest(self, quest_id: int) -> None:
        quest = self._services.data.quests.get(quest_id)
        if quest is None:  # pragma: no cover - the tile was built from a row
            return
        if not confirm(
            self._theme,
            title="Remove this quest?",
            question=(
                f'"{quest.title}" will be taken off the board, along with any '
                "steps you marked off against it. This cannot be undone."
            ),
            confirm_text="Remove quest",
            parent=self.window(),
        ):
            return
        self._services.quests.remove(quest_id)
        self.reload()

    def _collection_summary(self, collection: Collection) -> Card:
        card = Card(
            "The collection",
            collection.summary,
            theme=self._theme,
            icon_name="achievements",
            parent=self._collection_host,
        )
        meter = ProgressMeter(self._theme, thickness=10, parent=card)
        meter.set_fraction(collection.fraction)
        card.add_widget(meter)
        card.add_widget(
            secondary(
                _collection_caption(collection),
                parent=card,
                wrap=True,
            )
        )
        card.add_widget(
            caption(
                "Every achievement unlocks itself from what you record. None of "
                "them can be awarded by hand, and none rewards going without rest.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _collection_filters(self, collection: Collection) -> QWidget:
        """One chip per shelf, each carrying what it holds."""
        row = FlowRow(parent=self._collection_host)
        chips: list[QWidget] = []
        for info, unlocked, total in collection.category_counts:
            chip = FilterChip(
                info.label,
                value=info.key,
                count=total,
                parent=self._collection_host,
            )
            chip.setChecked(collection.filter.category == info.key)
            chip.setToolTip(f"{unlocked} of {total} earned")
            chip.clicked.connect(
                lambda _checked=False, key=info.key: self._on_category(key)
            )
            chips.append(chip)

        earned_only = FilterChip(
            "Earned only",
            value="earned",
            count=collection.unlocked,
            parent=self._collection_host,
        )
        earned_only.setChecked(collection.filter.unlocked_only)
        earned_only.clicked.connect(self._on_earned_only)
        chips.append(earned_only)

        if collection.filter.is_narrowed:
            clear = QPushButton("Clear", self._collection_host)
            clear.setObjectName("GhostButton")
            clear.clicked.connect(self._on_clear_filters)
            chips.append(clear)

        row.add_widgets(chips)
        return row

    def _on_category(self, key: str) -> None:
        self._collection_filter = self._collection_filter.with_category(key)
        self.reload()

    def _on_earned_only(self, checked: bool) -> None:
        self._collection_filter = self._collection_filter.with_unlocked_only(checked)
        self.reload()

    def _on_clear_filters(self) -> None:
        self._collection_filter = self._collection_filter.cleared()
        self.reload()

    def _just_earned_card(self, earned: tuple) -> Card:
        """The other piece of news: something was earned on this read."""
        heading = (
            f"{len(earned)} achievements earned"
            if len(earned) > 1
            else f"{earned[0].title} earned"
        )
        card = Card(
            heading,
            "From records you had already written down",
            theme=self._theme,
            icon_name="achievements",
            variant="accent",
            parent=self._host,
        )
        for record in earned:
            card.add_widget(
                InfoRow(
                    record.title,
                    meta=record.description,
                    trailing=f"+{record.xp_reward} XP" if record.xp_reward else "",
                    theme=self._theme,
                    parent=card,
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


def _collection_caption(collection: Collection) -> str:
    """One sentence about the shelf as a whole."""
    if collection.nothing_unlocked:
        return (
            "Nothing earned yet. Each card below says what it takes and how far "
            "your records have got."
        )
    remaining = collection.total - collection.unlocked
    if not remaining:
        return "Every achievement in the collection has been earned."
    return (
        f"{collection.unlocked} earned, {remaining} still to go. Each locked card "
        "says what it takes."
    )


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


def _finished_meta(card: QuestCard) -> str:
    """What a finished quest asked for, and when it was finished."""
    quest = card.quest
    when = quest.completed_at[:10] if quest.completed_at else None
    asked = f"{quest.target} {unit_for(quest.metric, quest.target)}"
    if when:
        try:
            return f"{asked} - finished {format_short_date(date.fromisoformat(when))}"
        except ValueError:  # pragma: no cover - stored dates are ISO
            pass
    return asked
