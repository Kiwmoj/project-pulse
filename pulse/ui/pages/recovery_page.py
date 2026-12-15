"""The Recovery Center: four questions, the student's own answers.

The page shows what was said and, when something was said, optional
suggestions that each name the answer they came from. There is no score here,
no traffic light and nothing that reads a rating as a symptom - a point the
page makes in writing rather than leaving to be assumed.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QPushButton, QWidget

from pulse.core.datetime_utils import today as today_date
from pulse.core.logging_setup import get_logger
from pulse.data.models import CheckIn
from pulse.services.recovery_service import (
    HISTORY_DAYS,
    NOT_MEDICAL,
    SCALES,
    RecoveryOverview,
)
from pulse.services.registry import Services
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.labels import badge, caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.rating_picker import RatingPicker
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.spark_bars import SparkBars

logger = get_logger(__name__)

_MAX_NOTES: Final[int] = 500


class RecoveryPage(BasePage):
    """Today's check-in, what it suggests, and the fortnight behind it."""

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
        self._overview: RecoveryOverview | None = None
        self._pickers: dict[str, RatingPicker] = {}

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        self._overview = self._services.recovery.overview()
        self._load_form(self._overview)
        self._render(self._overview)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Recovery",
                shell=self._spec,
                parent=self,
            )
        )

        form = Card(
            "How is today?",
            "Four questions, all optional",
            theme=self._theme,
            icon_name="mobility",
            parent=self,
        )
        self._save = QPushButton("Save check-in", form)
        self._save.setObjectName("PrimaryButton")
        self._save.clicked.connect(self._on_save)
        form.set_action(self._save)

        for scale in SCALES:
            picker = RatingPicker(scale, self._theme, parent=form)
            self._pickers[scale.field] = picker
            form.add_widget(picker)

        self._notes = QPlainTextEdit(form)
        self._notes.setPlaceholderText(
            "Anything worth remembering about today (optional)"
        )
        self._notes.setFixedHeight(72)
        form.add_widget(self._notes)
        form.add_widget(
            caption(
                f"{NOT_MEDICAL} Answer what you like and leave the rest.",
                parent=form,
                wrap=True,
            )
        )
        self._form = form
        self.add_widget(form)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)
        self.add_stretch()

    @property
    def _box(self):
        return self._host.layout()

    # ------------------------------------------------------------- the form

    def _load_form(self, overview: RecoveryOverview) -> None:
        """Put today's stored answers back in the form, if there are any."""
        entry = overview.today.entry
        for scale in SCALES:
            self._pickers[scale.field].set_value(
                getattr(entry, scale.field) if entry else None
            )
        self._notes.setPlainText((entry.notes if entry else "") or "")
        self._save.setText("Update check-in" if overview.today.exists else "Save check-in")

    def _on_save(self) -> None:
        """Write the whole form, including the questions left unanswered."""
        day = today_date()
        entry = CheckIn(
            entry_date=day,
            energy=self._pickers["energy"].value,
            sleep_quality=self._pickers["sleep_quality"].value,
            readiness=self._pickers["readiness"].value,
            soreness=self._pickers["soreness"].value,
            notes=self._notes.toPlainText().strip()[:_MAX_NOTES] or None,
        )
        if entry.is_empty and not self._services.recovery.for_day(day).exists:
            # Nothing was said and nothing was stored: writing an empty row
            # would claim a check-in that never happened.
            return
        self._services.recovery.save(entry)
        self.reload()
        self.data_changed.emit()

    # --------------------------------------------------------------- drawing

    def _render(self, overview: RecoveryOverview) -> None:
        clear_layout(self._box)

        if overview.today.exists:
            self._box.addWidget(self._today_card(overview))
        if overview.suggestions:
            self._box.addWidget(self._suggestions_card(overview))
        if overview.days_recorded:
            self._box.addWidget(self._trend_card(overview))
            self._box.addWidget(self._history_card(overview))
        else:
            self._box.addWidget(self._nothing_yet())

    def _nothing_yet(self) -> Card:
        card = Card(
            "Nothing recorded yet",
            "The history fills in as you answer",
            theme=self._theme,
            icon_name="mobility",
            parent=self._host,
        )
        card.add_widget(
            secondary(
                "A check-in is four ratings and a note. Pulse keeps them as you "
                "wrote them and uses them for one thing: suggesting an easier "
                "day when you have said you need one.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _today_card(self, overview: RecoveryOverview) -> Card:
        today = overview.today
        card = Card(
            "What you said about today",
            today.summary,
            theme=self._theme,
            icon_name="check-circle",
            parent=self._host,
        )
        row = hbox(spacing=8)
        for answer in today.answers:
            if answer.value is None:
                continue
            row.addWidget(badge(f"{answer.label} {answer.value}/5", parent=card))
        row.addStretch(1)
        card.add_layout(row)
        if today.notes:
            card.add_widget(styled_label(today.notes, "RowMeta", parent=card, wrap=True))
        return card

    def _suggestions_card(self, overview: RecoveryOverview) -> Card:
        card = Card(
            "What that might mean for today",
            "Suggestions, not instructions",
            theme=self._theme,
            icon_name="info",
            variant="accent",
            parent=self._host,
        )
        for suggestion in overview.suggestions:
            column = vbox(spacing=2)
            column.addWidget(
                styled_label(suggestion.text, "BodyText", parent=card, wrap=True)
            )
            column.addWidget(caption(f"Because {suggestion.because}.", parent=card))
            card.add_layout(column)
        card.add_widget(caption(NOT_MEDICAL, parent=card, wrap=True))
        return card

    def _trend_card(self, overview: RecoveryOverview) -> Card:
        card = Card(
            "Energy, as you rated it",
            f"The last {HISTORY_DAYS} days",
            theme=self._theme,
            icon_name="analytics",
            parent=self._host,
        )
        bars = SparkBars(self._theme, parent=card)
        bars.set_values(tuple(overview.trend))
        card.add_widget(bars)
        card.add_widget(
            caption(
                "Days you did not answer are blank rather than zero - Pulse "
                "does not fill them in.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _history_card(self, overview: RecoveryOverview) -> Card:
        card = Card(
            "Recent check-ins",
            f"{overview.days_recorded} of the last {HISTORY_DAYS} days",
            theme=self._theme,
            icon_name="list",
            parent=self._host,
        )
        for day in overview.history:
            card.add_widget(
                InfoRow(
                    day.when_label,
                    meta=day.summary,
                    theme=self._theme,
                    icon_name="mobility",
                    parent=card,
                )
            )
            if day.notes:
                card.add_widget(
                    styled_label(day.notes, "RowMeta", parent=card, wrap=True)
                )
        return card
