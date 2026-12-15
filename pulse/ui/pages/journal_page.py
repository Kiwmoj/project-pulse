"""The Fitness Journal: everything the student has written, and the filters.

The page is a search field, a row of tag chips, a period control, and the
entries themselves. Nothing on it is generated: an empty journal says so
and offers the form, rather than showing an example entry that was never
written.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.logging_setup import get_logger
from pulse.data.models import JournalEntry
from pulse.services.journal_service import (
    ALL_TIME,
    PERIOD_CHOICES,
    EntryCard,
    JournalOverview,
    mood_word,
)
from pulse.services.registry import Services
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.journal_dialog import JournalDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.chip import FilterChip
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import badge, caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.search_field import SearchField
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.segmented import SegmentedControl

logger = get_logger(__name__)

#: How many tag chips are offered before the list is cut short.
_MAX_CHIPS: Final[int] = 10


class JournalPage(BasePage):
    """Write, find, edit and remove entries."""

    #: Something was written or removed, so other pages should re-read.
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
        self._overview: JournalOverview | None = None
        self._search = ""
        self._tag: str | None = None
        self._period = ALL_TIME
        self._milestones_only = False

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        # Redrawing the entries is real work once there are years of records, and
        # coming back to a page nobody has written to since is the common
        # case, so it is only redrawn when something has changed.
        if self.records_changed_since_drawn(self._services.data.db.revision):
            self.reload()

    def reload(self) -> None:
        self._overview = self._services.journal.overview(
            search=self._search,
            tag=self._tag,
            period=self._period,
            milestones_only=self._milestones_only,
        )
        self._render(self._overview)
        self.mark_drawn(self._services.data.db.revision)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        header = PageHeader(
            self._spec.title,
            description=self._spec.subtitle,
            eyebrow="Journal",
            shell=self._spec,
            parent=self,
        )
        write = QPushButton("Write an entry", self)
        write.setObjectName("PrimaryButton")
        write.setCursor(Qt.CursorShape.PointingHandCursor)
        write.clicked.connect(self._new_entry)
        header.add_action(write)
        self.add_widget(header)

        self._search_field = SearchField(
            self._theme, placeholder="Search your writing and tags", parent=self
        )
        self._search_field.setMinimumWidth(180)
        self._search_field.query_changed.connect(self._on_search)
        self.add_widget(self._search_field)

        self._periods = SegmentedControl(PERIOD_CHOICES, current=self._period, parent=self)
        self._periods.changed.connect(self._on_period)
        periods = hbox(spacing=10)
        periods.addWidget(self._periods)
        periods.addStretch(1)
        self.add_layout(periods)

        self._chip_host = QFrame(self)
        vbox(self._chip_host, margins=0, spacing=8)
        self.add_widget(self._chip_host)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)
        self.add_stretch()

    @property
    def _box(self):
        return self._host.layout()

    # ------------------------------------------------------------- filtering

    def _on_search(self, text: str) -> None:
        self._search = text.strip()
        self.reload()

    def _on_period(self, key: str) -> None:
        self._period = key
        self.reload()

    def _toggle_tag(self, tag: str) -> None:
        self._tag = None if self._tag == tag else tag
        self.reload()

    def _toggle_milestones(self) -> None:
        self._milestones_only = not self._milestones_only
        self.reload()

    def _clear_filters(self) -> None:
        self._search = ""
        self._tag = None
        self._period = ALL_TIME
        self._milestones_only = False
        self._search_field.clear()
        self._periods.set_current(ALL_TIME, notify=False)
        self.reload()

    @property
    def _filtered(self) -> bool:
        return bool(
            self._search or self._tag or self._milestones_only or self._period != ALL_TIME
        )

    # --------------------------------------------------------------- drawing

    def _render(self, overview: JournalOverview) -> None:
        self._render_chips(overview)
        clear_layout(self._box)

        if overview.is_empty:
            self._box.addWidget(
                EmptyState(
                    "Nothing written yet",
                    "The journal is for the part no chart can hold: how a "
                    "session felt, what you would change, what finally went "
                    "right. Pulse never writes an entry for you.",
                    theme=self._theme,
                    icon_name="journal",
                    action_text="Write an entry",
                    on_action=self._new_entry,
                    parent=self._host,
                )
            )
            return

        self._box.addWidget(self._summary_card(overview))

        if overview.filtered_out:
            self._box.addWidget(
                EmptyState(
                    "Nothing matches those filters",
                    f"You have {overview.total_entries} entries. None of them "
                    "match what you are looking for.",
                    theme=self._theme,
                    icon_name="search",
                    action_text="Clear the filters",
                    on_action=self._clear_filters,
                    parent=self._host,
                )
            )
            return

        shown = len(overview.cards)
        self._box.addWidget(
            SectionHeader(
                "Milestones" if self._milestones_only else "Entries",
                hint=f"{shown} shown" if self._filtered else None,
                parent=self._host,
            )
        )
        for card in overview.cards:
            self._box.addWidget(self._entry_card(card))

    def _render_chips(self, overview: JournalOverview) -> None:
        box = self._chip_host.layout()
        clear_layout(box)
        if not overview.tags and not overview.milestones:
            self._chip_host.setVisible(False)
            return
        self._chip_host.setVisible(True)

        row = FlowRow(horizontal_spacing=7, vertical_spacing=7, parent=self._chip_host)
        if overview.milestones:
            chip = FilterChip(
                "Milestones",
                value="milestones",
                count=overview.milestones,
                parent=self._chip_host,
            )
            chip.setChecked(self._milestones_only)
            chip.setToolTip("Show only the entries you marked as milestones")
            chip.clicked.connect(self._toggle_milestones)
            row.add_widget(chip)
        for tag, count in overview.tags[:_MAX_CHIPS]:
            chip = FilterChip(tag, value=tag, count=count, parent=self._chip_host)
            chip.setChecked(self._tag == tag)
            chip.clicked.connect(lambda _checked=False, name=tag: self._toggle_tag(name))
            row.add_widget(chip)
        if self._filtered:
            clear = QPushButton("Clear", self._chip_host)
            clear.setObjectName("LinkButton")
            clear.setCursor(Qt.CursorShape.PointingHandCursor)
            clear.clicked.connect(self._clear_filters)
            row.add_widget(clear)
        box.addWidget(row)

    def _summary_card(self, overview: JournalOverview) -> Card:
        card = Card(
            "Your journal",
            overview.summary,
            theme=self._theme,
            icon_name="journal",
            parent=self._host,
        )
        card.add_widget(
            caption(
                "Entries are stored in your local database and nowhere else.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _entry_card(self, card: EntryCard) -> Card:
        entry = card.entry
        holder = Card(
            card.heading,
            card.meta,
            theme=self._theme,
            icon_name="sparkle" if entry.is_milestone else "journal",
            variant="accent" if entry.is_milestone else "default",
            parent=self._host,
        )
        holder.add_widget(styled_label(entry.body, "BodyText", parent=holder, wrap=True))

        if entry.tags or entry.mood is not None:
            row = hbox(spacing=8)
            if entry.mood is not None:
                row.addWidget(badge(mood_word(entry.mood), variant="violet", parent=holder))
            for tag in entry.tags:
                row.addWidget(badge(tag, parent=holder))
            row.addStretch(1)
            holder.add_layout(row)

        buttons = hbox(spacing=8)
        buttons.addStretch(1)
        buttons.addWidget(
            self._link(
                "Unmark" if entry.is_milestone else "Mark as milestone",
                lambda: self._toggle_milestone(entry),
                holder,
            )
        )
        buttons.addWidget(self._link("Edit", lambda: self._edit_entry(entry), holder))
        buttons.addWidget(self._link("Delete", lambda: self._remove_entry(entry), holder))
        holder.add_layout(buttons)
        return holder

    def _link(self, text: str, handler, parent: QWidget) -> QPushButton:
        button = QPushButton(text, parent)
        button.setObjectName("GhostButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    # --------------------------------------------------------------- actions

    def _new_entry(self) -> None:
        dialog = JournalDialog(
            self._theme,
            activities=self._services.journal.day_activities(),
            known_tags=tuple(tag for tag, _count in self._services.journal.tags()),
            parent=self.window(),
        )
        if not dialog.exec():
            return
        entry = dialog.result_entry()
        self._services.journal.create(
            body=entry.body,
            day=entry.entry_date,
            title=entry.title,
            mood=entry.mood,
            tags=entry.tags,
            activity_id=entry.activity_id,
            is_milestone=entry.is_milestone,
        )
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _edit_entry(self, entry: JournalEntry) -> None:
        dialog = JournalDialog(
            self._theme,
            entry=entry,
            activities=self._services.journal.day_activities(entry.entry_date),
            known_tags=tuple(tag for tag, _count in self._services.journal.tags()),
            parent=self.window(),
        )
        if not dialog.exec():
            return
        self._services.journal.update(dialog.result_entry())
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _toggle_milestone(self, entry: JournalEntry) -> None:
        if entry.id is None:  # pragma: no cover - cards come from stored rows
            return
        self._services.journal.mark_milestone(entry.id, not entry.is_milestone)
        self.reload()
        self.data_changed.emit()

    def _remove_entry(self, entry: JournalEntry) -> None:
        if entry.id is None:  # pragma: no cover - cards come from stored rows
            return
        if not confirm(
            self._theme,
            title="Delete this entry?",
            question=(
                f'"{entry.heading}" and its tags will be deleted. Nothing else '
                "keeps a copy, so this cannot be undone."
            ),
            confirm_text="Delete",
            parent=self.window(),
        ):
            return
        self._services.journal.remove(entry.id)
        self.reload()
        self.data_changed.emit()
