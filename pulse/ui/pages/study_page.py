"""Study Mode: the focus clock, and what the clock has recorded.

The timer is built once and never rebuilt, so a session keeps running while
the student looks at another page. Everything below it is redrawn from the
database on every visit, which is why the two can never disagree: the clock
reports, the database remembers.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.core.datetime_utils import format_duration
from pulse.core.logging_setup import get_logger
from pulse.data.models import FocusSession
from pulse.services.registry import Services
from pulse.services.study_service import (
    BREAK_AFTER_MINUTES,
    HISTORY_DAYS,
    StudyOverview,
)
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.focus_timer import FocusTimer
from pulse.ui.widgets.labels import badge, caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)

#: How wide a figure tile wants to be before the grid adds a column.
_TILE_WIDTH: Final[int] = 200


class StudyPage(BasePage):
    """The focus timer, today's total, and the sessions behind it."""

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
        self._overview: StudyOverview | None = None
        self._session: FocusSession | None = None

        # A session left running by a previous run of Pulse is closed here,
        # keeping the seconds it had reached.
        closed = self._services.study.reconcile()
        if closed:
            logger.info("Study page closed %s interrupted session(s)", len(closed))

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        """Redraw everything except the clock, which keeps its own time."""
        self._overview = self._services.study.overview()
        self._render(self._overview)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Study",
                parent=self,
            )
        )

        self._timer = FocusTimer(self._theme, parent=self)
        self._timer.started.connect(self._on_started)
        self._timer.progressed.connect(self._on_progress)
        self._timer.completed.connect(self._on_completed)
        self._timer.stopped.connect(self._on_stopped)
        self.add_widget(self._timer)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)
        self.add_stretch()

    @property
    def _box(self):
        return self._host.layout()

    # ---------------------------------------------------------- the clock

    def _on_started(self, planned_minutes: int, subject: str) -> None:
        self._session = self._services.study.start(
            planned_minutes=planned_minutes, subject=subject or None
        )

    def _on_progress(self, focus_seconds: int, break_seconds: int) -> None:
        if self._session is None or self._session.id is None:
            return
        self._services.study.record(
            self._session.id, focus_seconds=focus_seconds, break_seconds=break_seconds
        )

    def _on_completed(self, focus_seconds: int, break_seconds: int) -> None:
        self._close(focus_seconds, break_seconds, finished=True)

    def _on_stopped(self, focus_seconds: int, break_seconds: int) -> None:
        self._close(focus_seconds, break_seconds, finished=False)

    def _close(self, focus_seconds: int, break_seconds: int, *, finished: bool) -> None:
        if self._session is None or self._session.id is None:
            return
        close = self._services.study.finish if finished else self._services.study.stop
        close(
            self._session.id,
            focus_seconds=focus_seconds,
            break_seconds=break_seconds,
            notes=self._timer.notes or None,
        )
        self._session = None
        self.reload()
        self.data_changed.emit()

    def shut_down(self) -> None:
        """Close an open session when the window is closing.

        Recorded as stopped rather than interrupted, because the student did
        end it - they closed Pulse - and the seconds are the ones on the clock
        at that moment rather than a guess.
        """
        if self._timer.is_active:
            self._timer.stop_session()

    # --------------------------------------------------------------- drawing

    def _render(self, overview: StudyOverview) -> None:
        clear_layout(self._box)

        if overview.is_empty:
            self._box.addWidget(self._nothing_yet())
            return

        prompt = overview.prompt
        if prompt is not None:
            self._box.addWidget(self._break_card(prompt))
        self._box.addWidget(self._today_card(overview))
        self._box.addWidget(self._figures(overview))
        self._box.addWidget(self._fortnight(overview))
        if overview.subjects:
            self._box.addWidget(self._subjects(overview))
        if overview.history:
            self._box.addWidget(self._history(overview))

    def _nothing_yet(self) -> EmptyState:
        return EmptyState(
            "No study recorded yet",
            "Set a length, press start, and Pulse counts the time. It records "
            "what the clock actually ran - nothing is rounded up, and studying "
            "earns no points, so there is nothing here to game.",
            theme=self._theme,
            icon_name="timer",
            bullets=(
                "The clock is written down as it runs, so a crash costs seconds",
                "Paused time is not counted as focus",
                f"After {BREAK_AFTER_MINUTES} minutes in a day, a short walk is suggested",
            ),
            parent=self._host,
        )

    def _break_card(self, prompt) -> Card:
        """The one suggestion this page makes, and only when it is earned."""
        blocked = prompt.blocked_by is not None
        card = Card(
            "Worth getting up" if not blocked else "A walk when you are free",
            f"{prompt.minutes} minutes",
            theme=self._theme,
            icon_name="walk",
            variant="default" if blocked else "accent",
            parent=self._host,
        )
        card.add_widget(secondary(prompt.reason, parent=card, wrap=True))
        if blocked:
            card.add_widget(
                caption(
                    f"Not now: {prompt.blocked_by}. Pulse does not interrupt "
                    "what you have written in your timetable.",
                    parent=card,
                    wrap=True,
                )
            )
        return card

    def _today_card(self, overview: StudyOverview) -> Card:
        day = overview.today
        card = Card(
            "Today",
            day.summary,
            theme=self._theme,
            icon_name="timer",
            parent=self._host,
        )
        card.set_action(badge(day.total_label, variant="accent", parent=card))
        if day.subjects:
            row = hbox(spacing=8)
            for total in day.subjects[:4]:
                row.addWidget(
                    badge(f"{total.subject} {total.label}", parent=card)
                )
            row.addStretch(1)
            card.add_layout(row)
        if day.break_seconds >= 60:
            card.add_widget(
                caption(
                    f"{format_duration(day.break_minutes)} of that was break time, "
                    "counted separately.",
                    parent=card,
                    wrap=True,
                )
            )
        return card

    def _figures(self, overview: StudyOverview) -> QWidget:
        day = overview.today
        tiles = [
            StatTile(
                "Today",
                day.total_label,
                theme=self._theme,
                hint="focus recorded",
                parent=self._host,
            ),
            StatTile(
                "Sessions today",
                str(day.sessions),
                theme=self._theme,
                hint="each one written down",
                parent=self._host,
            ),
            StatTile(
                "Longest today",
                day.longest_label if day.sessions else "-",
                theme=self._theme,
                hint="in one stretch",
                parent=self._host,
            ),
            StatTile(
                "Last fortnight",
                format_duration(overview.fortnight_minutes),
                theme=self._theme,
                hint=f"over {HISTORY_DAYS} days",
                parent=self._host,
            ),
        ]
        return build_responsive_grid(
            tiles, columns=4, min_item_width=_TILE_WIDTH, gap=14, parent=self._host
        )

    def _fortnight(self, overview: StudyOverview) -> Card:
        card = Card(
            "The last fortnight",
            "Minutes of focus a day",
            theme=self._theme,
            icon_name="analytics",
            parent=self._host,
        )
        bars = SparkBars(self._theme, parent=card)
        bars.set_values(tuple(overview.daily))
        card.add_widget(bars)
        card.add_widget(
            caption(
                "Empty days are empty on purpose. There is no streak here to break.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _subjects(self, overview: StudyOverview) -> Card:
        card = Card(
            "Where the time went",
            f"Named subjects, last {HISTORY_DAYS} days",
            theme=self._theme,
            icon_name="book",
            parent=self._host,
        )
        for total in overview.subjects:
            card.add_widget(
                InfoRow(
                    total.subject,
                    meta="Only sessions you named count towards this",
                    trailing=total.label,
                    theme=self._theme,
                    icon_name="book",
                    parent=card,
                )
            )
        return card

    def _history(self, overview: StudyOverview) -> Card:
        card = Card(
            "Recent sessions",
            f"The last {len(overview.history)}",
            theme=self._theme,
            icon_name="list",
            parent=self._host,
        )
        for entry in overview.history:
            card.add_widget(
                InfoRow(
                    entry.title,
                    meta=entry.meta,
                    trailing=entry.duration_label,
                    theme=self._theme,
                    icon_name="timer",
                    parent=card,
                )
            )
            if entry.session.notes:
                # The student's own words, kept under the session they belong to.
                card.add_widget(
                    styled_label(entry.session.notes, "RowMeta", parent=card, wrap=True)
                )
        return card
