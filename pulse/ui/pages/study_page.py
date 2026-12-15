"""Study Mode: the focus clock, and what the clock has recorded.

The timer is built once and never rebuilt, so a session keeps running while
the student looks at another page. Everything below it is redrawn from the
database on every visit, which is why the two can never disagree: the clock
reports, the database remembers.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_duration
from pulse.core.logging_setup import get_logger
from pulse.data.models import FocusSession
from pulse.services.exam_service import (
    EASY_DAY_MINUTES,
    ExamOverview,
    WORKLOAD_DAYS,
    WorkloadDay,
)
from pulse.services.registry import Services
from pulse.services.study_service import (
    BREAK_AFTER_MINUTES,
    HISTORY_DAYS,
    StudyOverview,
)
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.exam_dialog import ExamDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.exam_tile import ExamTile
from pulse.ui.widgets.focus_timer import FocusTimer
from pulse.ui.widgets.labels import badge, caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)

#: The sections this page holds. Focus is the one it opens on.
FOCUS_SECTION: Final[str] = "focus"
EXAMS_SECTION: Final[str] = "exams"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Focus", FOCUS_SECTION),
    ("Exams", EXAMS_SECTION),
)
SECTIONS: Final[frozenset[str]] = frozenset({FOCUS_SECTION, EXAMS_SECTION})

#: How wide a figure tile wants to be before the grid adds a column.
_TILE_WIDTH: Final[int] = 200
#: An exam card carries buttons, so it asks for more room.
_EXAM_WIDTH: Final[int] = 340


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
        self._exams: ExamOverview | None = None
        self._session: FocusSession | None = None
        self._section: str = FOCUS_SECTION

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
        self._exams = self._services.exams.overview()
        self._render(self._overview)
        self._render_exams(self._exams)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Study",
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

        self._timer = FocusTimer(self._theme, parent=self)
        self._timer.started.connect(self._on_started)
        self._timer.progressed.connect(self._on_progress)
        self._timer.completed.connect(self._on_completed)
        self._timer.stopped.connect(self._on_stopped)
        self.add_widget(self._timer)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)

        self._exam_host = QFrame(self)
        vbox(self._exam_host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._exam_host)
        self._exam_host.setVisible(False)
        self.add_stretch()

    @property
    def _box(self):
        return self._host.layout()

    @property
    def _exam_box(self):
        return self._exam_host.layout()

    def _on_section(self, key: str) -> None:
        if key not in SECTIONS:  # pragma: no cover - the control offers no others
            return
        self._section = key
        focus = key == FOCUS_SECTION
        # The clock stays on screen only in its own section, but it keeps
        # running either way: hiding it does not stop it.
        self._timer.setVisible(focus)
        self._host.setVisible(focus)
        self._exam_host.setVisible(not focus)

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

    # ---------------------------------------------------------------- exams

    def _render_exams(self, overview: ExamOverview) -> None:
        clear_layout(self._exam_box)
        self._exam_box.addWidget(self._exam_summary(overview))

        if overview.is_empty:
            self._exam_box.addWidget(
                EmptyState(
                    "Nothing written down yet",
                    "Add an exam, a test or a deadline and Pulse counts the days "
                    "to it and the revision you record for that subject. It adds "
                    "one entry of its own - your timetable is not touched.",
                    theme=self._theme,
                    icon_name="clipboard-check",
                    action_text="Add an exam or deadline",
                    on_action=self._new_exam,
                    parent=self._exam_host,
                )
            )
            return

        if overview.upcoming:
            self._exam_box.addWidget(
                SectionHeader(
                    "Coming up",
                    hint="Nearest first",
                    parent=self._exam_host,
                )
            )
            self._exam_box.addWidget(self._exam_grid(overview.upcoming))

        busy = overview.busy_days
        if busy:
            self._exam_box.addWidget(
                SectionHeader(
                    "The heavy days",
                    hint=f"Next {WORKLOAD_DAYS} days, from what you wrote down",
                    parent=self._exam_host,
                )
            )
            self._exam_box.addWidget(self._busy_days(busy))

        if overview.past:
            self._exam_box.addWidget(SectionHeader("Behind you", parent=self._exam_host))
            self._exam_box.addWidget(self._past_exams(overview.past))

    def _exam_summary(self, overview: ExamOverview) -> Card:
        card = Card(
            "Exams and deadlines",
            overview.summary,
            theme=self._theme,
            icon_name="clipboard-check",
            parent=self._exam_host,
        )
        add = QPushButton("Add an exam", card)
        add.setObjectName("PrimaryButton")
        add.clicked.connect(self._new_exam)
        card.set_action(add)
        if overview.upcoming and overview.planned_minutes:
            card.add_widget(
                secondary(
                    f"{format_duration(overview.recorded_minutes)} recorded against "
                    f"{format_duration(overview.planned_minutes)} of revision you have "
                    "set yourself.",
                    parent=card,
                    wrap=True,
                )
            )
        card.add_widget(
            caption(
                "Pulse never moves, shortens or deletes anything in your "
                "timetable. It only says what is coming.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _exam_grid(self, cards) -> QWidget:
        tiles = []
        for card in cards:
            tile = ExamTile(card, self._theme, parent=self._exam_host)
            tile.edit_requested.connect(self._edit_exam)
            tile.done_requested.connect(self._mark_done)
            tile.remove_requested.connect(self._remove_exam)
            tile.study_requested.connect(self._study_for)
            tiles.append(tile)
        return build_responsive_grid(
            tiles, columns=2, min_item_width=_EXAM_WIDTH, gap=16, parent=self._exam_host
        )

    def _busy_days(self, days: tuple[WorkloadDay, ...]) -> Card:
        card = Card(
            "Days worth knowing about",
            f"{len(days)} of the next {WORKLOAD_DAYS}",
            theme=self._theme,
            icon_name="calendar-days",
            parent=self._exam_host,
        )
        for day in days:
            card.add_widget(
                InfoRow(
                    day.weekday_label,
                    meta=day.reason,
                    trailing=format_duration(day.total_minutes) if day.total_minutes else None,
                    theme=self._theme,
                    icon_name="alert" if day.sittings else "clock",
                    parent=card,
                )
            )
            suggestion = day.suggestion
            if suggestion:
                card.add_widget(caption(suggestion, parent=card, wrap=True))
        card.add_widget(
            caption(
                f"A {EASY_DAY_MINUTES} minute walk, or nothing at all, is the "
                "whole of the advice. Pulse does not reorganise your week.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _past_exams(self, cards) -> Card:
        card = Card(
            "Behind you",
            f"The last {len(cards)}",
            theme=self._theme,
            icon_name="check-circle",
            parent=self._exam_host,
        )
        for entry in cards:
            card.add_widget(
                InfoRow(
                    entry.title,
                    meta=f"{entry.kind_label} - {entry.when}",
                    trailing_badge="Done" if entry.is_done else entry.countdown,
                    theme=self._theme,
                    icon_name="check",
                    parent=card,
                )
            )
        return card

    # -------------------------------------------------------- exam actions

    def _new_exam(self) -> None:
        dialog = ExamDialog(
            self._theme,
            subjects=self._services.exams.subjects(),
            parent=self.window(),
        )
        if not dialog.exec():
            return
        self._services.exams.add(dialog.result_assessment())
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _edit_exam(self, assessment_id: int) -> None:
        assessment = self._services.exams.get(assessment_id)
        if assessment is None:  # pragma: no cover - the tile came from a row
            return
        dialog = ExamDialog(
            self._theme,
            assessment=assessment,
            subjects=self._services.exams.subjects(),
            parent=self.window(),
        )
        if not dialog.exec():
            return
        self._services.exams.update(dialog.result_assessment())
        dialog.deleteLater()
        self.reload()
        self.data_changed.emit()

    def _mark_done(self, assessment_id: int) -> None:
        """Sat, or handed in. It stays on record either way."""
        self._services.exams.set_done(assessment_id, True)
        self.reload()
        self.data_changed.emit()

    def _remove_exam(self, assessment_id: int) -> None:
        assessment = self._services.exams.get(assessment_id)
        if assessment is None:  # pragma: no cover - the tile came from a row
            return
        if not confirm(
            self._theme,
            title="Remove this?",
            question=(
                f'"{assessment.title}" will be removed, along with the countdown '
                "and the revision target you set for it. This cannot be undone."
            ),
            confirm_text="Remove",
            parent=self.window(),
        ):
            return
        self._services.exams.delete(assessment_id)
        self.reload()
        self.data_changed.emit()

    def _study_for(self, subject: str) -> None:
        """Put the subject in the clock and show it. Nothing starts by itself."""
        self._timer.set_subject(subject)
        self._on_section(FOCUS_SECTION)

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
