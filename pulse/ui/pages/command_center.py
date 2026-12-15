"""The Command Center dashboard.

Every figure on this page is read from the database in one pass, through a
:class:`~pulse.services.dashboard_service.DashboardSnapshot` and the
scheduling engine. A section with no data renders an empty state saying so;
the page never shows a placeholder number, and the suggestions always carry
the sentence that explains them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.core.datetime_utils import (
    format_duration,
    format_full_date,
    now as clock_now,
    today,
)
from pulse.services.dashboard_service import DashboardSnapshot
from pulse.services.registry import Services
from pulse.ui.navigation import PageSpec, page_for_key
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.charts import WeeklyActivityChart
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.labels import caption, secondary
from pulse.ui.widgets.layout_helpers import divider, hbox, vbox
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.stat_tile import StatTile
from pulse.ui.widgets.suggestion_card import SuggestionCard
from pulse.ui.widgets.timeline import DayTimeline

#: Pages offered as quick shortcuts, in order.
_QUICK_LINKS: Final[tuple[str, ...]] = (
    "schedule",
    "activity",
    "training",
    "journal",
    "analytics",
    "settings",
)

#: How many commitments and activities the dashboard lists before it defers
#: to the page that owns them.
_TIMELINE_LIMIT: Final[int] = 4
_RECENT_LIMIT: Final[int] = 4
#: Three cards across, until the window is too narrow for three.
_SCHOOL_CARD_WIDTH: Final[int] = 260


class CommandCenterPage(BasePage):
    """The dashboard shown when Pulse opens."""

    #: Record an activity. Carries a ``Suggestion`` when one started it.
    log_activity_requested = Signal(object)
    #: Open the activity feed filtered to one day. Carries a ``date``.
    day_requested = Signal(object)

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
        self._snapshot: DashboardSnapshot | None = None
        self.refresh()

    # ----------------------------------------------------------- shell hooks

    @property
    def snapshot(self) -> DashboardSnapshot | None:
        """What the page is currently showing, for tests and for the shell."""
        return self._snapshot

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        """Re-read every section from the database and rebuild the page."""
        self._snapshot = self._services.dashboard.snapshot()
        self._suggestions = self._services.recommendations.suggestions(
            reference=today(), now=clock_now().time(), limit=3
        )
        self.clear_body()
        self._build()

    # --------------------------------------------------------------- content

    def _build(self) -> None:
        snapshot = self._snapshot
        if snapshot is None:  # pragma: no cover - refresh always runs first
            return

        self._build_welcome(snapshot)
        self._build_overview(snapshot)
        self._build_week(snapshot)
        self._build_today(snapshot)
        self._build_recent(snapshot)
        self._build_school(snapshot)
        self._build_suggestions()
        self._build_quick_links()
        self.add_stretch()

    # ------------------------------------------------------- A. welcome

    def _build_welcome(self, snapshot: DashboardSnapshot) -> None:
        name = snapshot.display_name.split()[0] if snapshot.display_name else ""
        heading = f"{_greeting(snapshot.generated_at)}, {name}" if name else "Welcome to Pulse"

        header = PageHeader(
            heading,
            eyebrow=self.spec.label,
            description=_day_summary(snapshot),
            shell=self.spec,
            parent=self,
        )

        record = QPushButton("Record activity", self)
        record.setObjectName("PrimaryButton")
        record.setCursor(Qt.CursorShape.PointingHandCursor)
        record.setToolTip("Add an activity to your history")
        record.clicked.connect(lambda: self.log_activity_requested.emit(None))
        header.add_action(record)

        if not snapshot.display_name:
            settings = QPushButton("Open Settings", self)
            settings.setObjectName("GhostButton")
            settings.setCursor(Qt.CursorShape.PointingHandCursor)
            settings.clicked.connect(lambda: self.navigate_requested.emit("settings"))
            header.add_action(settings)

        self.add_widget(header)

        date_row = hbox(spacing=10)
        date_row.addWidget(caption(format_full_date(snapshot.overview.day).upper(), parent=self))
        date_row.addStretch(1)
        self.add_layout(date_row)

    # ---------------------------------------------- B. activity overview

    def _build_overview(self, snapshot: DashboardSnapshot) -> None:
        self.add_widget(SectionHeader("This week", hint="Recorded on this device", parent=self))
        week = snapshot.week
        progress = snapshot.progress

        # A week with nothing in it reads "0 min", not a dash. The figure is
        # not missing - it is a counted zero, because nothing was recorded -
        # and four dashes in a row look like a page that failed to load.
        tiles: list[QWidget] = [
            StatTile(
                "Active time",
                format_duration(week.total_minutes) if week.total_minutes else "0 min",
                hint=f"Week of {week.start.strftime('%d %b')}",
                theme=self.theme,
                icon_name="timer",
                parent=self,
            ),
            StatTile(
                "Sessions",
                str(week.session_count),
                hint="Activities completed this week",
                theme=self.theme,
                icon_name="check-circle",
                parent=self,
            ),
            StatTile(
                "Frequency",
                f"{week.active_days}/7",
                hint="Days with something recorded",
                theme=self.theme,
                icon_name="calendar-days",
                parent=self,
            ),
            StatTile(
                "Streak",
                str(progress.streak_days),
                unit="days" if progress.streak_days != 1 else "day",
                hint="Consecutive active days",
                theme=self.theme,
                icon_name="flame",
                parent=self,
            ),
        ]
        if week.total_distance_km:
            tiles.insert(
                3,
                StatTile(
                    "Distance",
                    f"{week.total_distance_km:g}",
                    unit="km",
                    hint="Where distance was recorded",
                    theme=self.theme,
                    icon_name="route",
                    parent=self,
                ),
            )

        self.add_widget(
            build_responsive_grid(
                tiles,
                columns=len(tiles),
                min_item_width=182,
                gap=self.theme.metrics.grid_gap,
                parent=self,
            )
        )

    # ----------------------------------------------------- C. weekly chart

    def _build_week(self, snapshot: DashboardSnapshot) -> None:
        week = snapshot.week
        card = Card(
            "Weekly activity",
            f"{format_full_date(week.start)} to {format_full_date(week.end)}",
            theme=self.theme,
            icon_name="analytics",
            parent=self,
        )

        if week.is_empty:
            card.add_widget(
                EmptyState(
                    "No movement recorded this week",
                    "This chart fills in as you record activity. Each bar is one day of "
                    "recorded minutes - never an estimate.",
                    theme=self.theme,
                    icon_name="analytics",
                    action_text="Record activity",
                    on_action=lambda: self.log_activity_requested.emit(None),
                    parent=self,
                )
            )
        else:
            chart = WeeklyActivityChart(self.theme, parent=self)
            chart.set_week(week)
            chart.setToolTip("Hover a day for its total; click one to open it")
            chart.day_selected.connect(self.day_requested.emit)
            card.add_widget(chart)

            card.add_widget(divider(parent=self))
            summary = FlowRow(
                horizontal_spacing=self.theme.metrics.grid_gap,
                vertical_spacing=10,
                parent=card,
            )
            summary.add_widgets(
                _inline_stat(card, label, value) for label, value in _week_facts(week)
            )
            card.add_widget(summary)

        self.add_widget(card)

    # ---------------------------------------------------- D. today's schedule

    def _build_today(self, snapshot: DashboardSnapshot) -> None:
        self.add_widget(SectionHeader("Today", parent=self))

        schedule_card = Card(
            "Today's schedule",
            _schedule_subtitle(snapshot),
            theme=self.theme,
            icon_name="calendar-clock",
            parent=self,
        )
        open_schedule = QPushButton("Open schedule", self)
        open_schedule.setObjectName("LinkButton")
        open_schedule.setCursor(Qt.CursorShape.PointingHandCursor)
        open_schedule.clicked.connect(lambda: self.navigate_requested.emit("schedule"))
        schedule_card.set_action(open_schedule)

        day = self._services.schedule.day(snapshot.overview.day)
        if day.is_empty:
            schedule_card.add_widget(
                EmptyState(
                    "Nothing timetabled for today",
                    "Add your lessons, study periods and clubs in My Schedule and they "
                    "will appear here, with the free time between them.",
                    theme=self.theme,
                    icon_name="calendar-clock",
                    action_text="Open My Schedule",
                    on_action=lambda: self.navigate_requested.emit("schedule"),
                    parent=self,
                )
            )
        else:
            timeline = DayTimeline(self.theme, parent=self)
            gaps = self._services.schedule.free_gaps(
                snapshot.overview.day.weekday(), after=clock_now().time()
            )
            timeline.set_day(
                day, now=clock_now().time(), gaps=gaps, limit=_TIMELINE_LIMIT
            )
            timeline.entry_selected.connect(lambda _id: self.navigate_requested.emit("schedule"))
            schedule_card.add_widget(timeline)

        self.add_widget(schedule_card)

    # ----------------------------------------------------- E. recent activity

    def _build_recent(self, snapshot: DashboardSnapshot) -> None:
        card = Card(
            "Recent activity",
            "Your most recent sessions",
            theme=self.theme,
            icon_name="activity",
            parent=self,
        )
        open_feed = QPushButton("Open activity", self)
        open_feed.setObjectName("LinkButton")
        open_feed.setCursor(Qt.CursorShape.PointingHandCursor)
        open_feed.clicked.connect(lambda: self.navigate_requested.emit("activity"))
        card.set_action(open_feed)

        if not snapshot.recent:
            card.add_widget(
                EmptyState(
                    "No activity recorded yet",
                    "Record a walk, a run, a training session or a study break and it "
                    "will appear here with its duration and distance.",
                    theme=self.theme,
                    icon_name="activity",
                    action_text="Record activity",
                    on_action=lambda: self.log_activity_requested.emit(None),
                    parent=self,
                )
            )
        else:
            for activity in snapshot.recent[:_RECENT_LIMIT]:
                card.add_widget(ActivityRow(activity, self.theme, parent=self))

        self.add_widget(card)

    # ------------------------------------------ E2. school and well-being

    def _build_school(self, snapshot: DashboardSnapshot) -> None:
        """Study, what is coming, and what the student said about today.

        Three cards, each read from its own table. Nothing here is estimated,
        and the check-in card shows what was said rather than a score made
        out of it.
        """
        school = snapshot.school
        self.add_widget(
            SectionHeader(
                "School and how you are",
                hint="All of it read from your own records",
                parent=self,
            )
        )

        focus = Card(
            "Focus today",
            school.focus_label,
            theme=self.theme,
            icon_name="timer",
            parent=self,
        )
        open_study = QPushButton("Open Study", focus)
        open_study.setObjectName("LinkButton")
        open_study.setCursor(Qt.CursorShape.PointingHandCursor)
        open_study.clicked.connect(lambda: self.navigate_requested.emit("study"))
        focus.set_action(open_study)
        focus.add_widget(
            secondary(
                "Focus time earns no points here, and skipping a day costs "
                "none."
                if not school.focus_minutes
                else "Recorded by the clock on the Study page.",
                parent=focus,
                wrap=True,
            )
        )

        exams = Card(
            "Next up",
            school.exam_label,
            theme=self.theme,
            icon_name="clipboard-check",
            parent=self,
        )
        open_exams = QPushButton("Open Exams", exams)
        open_exams.setObjectName("LinkButton")
        open_exams.setCursor(Qt.CursorShape.PointingHandCursor)
        open_exams.clicked.connect(lambda: self.navigate_requested.emit("study"))
        exams.set_action(open_exams)
        if school.assessments_ahead > 1:
            exams.add_widget(
                secondary(
                    f"{school.assessments_ahead} written down in the weeks ahead.",
                    parent=exams,
                    wrap=True,
                )
            )

        checkin = Card(
            "Today's check-in",
            school.checkin_label,
            theme=self.theme,
            icon_name="mobility",
            parent=self,
        )
        open_recovery = QPushButton(
            "Check in" if not school.checked_in else "Open Recovery", checkin
        )
        open_recovery.setObjectName(
            "PrimaryButton" if not school.checked_in else "LinkButton"
        )
        open_recovery.setCursor(Qt.CursorShape.PointingHandCursor)
        open_recovery.clicked.connect(lambda: self.navigate_requested.emit("recovery"))
        checkin.set_action(open_recovery)
        if school.lighter_day:
            checkin.add_widget(
                secondary(
                    "You said today is a heavy one. The suggestion below is an "
                    "easy day, and that is the whole of it.",
                    parent=checkin,
                    wrap=True,
                )
            )

        self.add_widget(
            build_responsive_grid(
                [focus, exams, checkin],
                columns=3,
                min_item_width=_SCHOOL_CARD_WIDTH,
                gap=16,
                parent=self,
            )
        )

    # -------------------------------------------------- F. suggested activity

    def _build_suggestions(self) -> None:
        self.add_widget(
            SectionHeader(
                "Suggested",
                hint="Worked out from your timetable and your history",
                parent=self,
            )
        )
        card = Card(
            "Suggested activities",
            "Each suggestion says what it is based on",
            theme=self.theme,
            icon_name="sparkle",
            parent=self,
        )

        if not self._suggestions:
            card.add_widget(
                EmptyState(
                    "Nothing to suggest yet",
                    "Suggestions come from your own timetable and activity history. "
                    "Add a few lessons or record an activity and Pulse will start "
                    "finding the gaps - it will not invent a plan from nothing.",
                    theme=self.theme,
                    icon_name="sparkle",
                    action_text="Open My Schedule",
                    on_action=lambda: self.navigate_requested.emit("schedule"),
                    parent=self,
                )
            )
        else:
            for suggestion in self._suggestions:
                item = SuggestionCard(suggestion, self.theme, parent=self)
                item.accepted.connect(self.log_activity_requested.emit)
                card.add_widget(item)

        self.add_widget(card)

    # -------------------------------------------------------- quick navigation

    def _build_quick_links(self) -> None:
        self.add_widget(SectionHeader("Jump to", parent=self))
        card = Card(
            "Quick navigation",
            "Jump straight to another part of Pulse",
            theme=self.theme,
            icon_name="layers",
            parent=self,
        )

        buttons: list[QWidget] = []
        for key in _QUICK_LINKS:
            spec = page_for_key(key)
            button = QPushButton(spec.label, self)
            button.setObjectName("QuickAction")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setIcon(self.theme.icon(spec.icon, "accent"))
            button.setToolTip(spec.summary)
            button.clicked.connect(lambda _checked=False, page=key: self.navigate_requested.emit(page))
            buttons.append(button)

        card.add_widget(
            build_responsive_grid(
                buttons,
                columns=3,
                min_item_width=185,
                gap=self.theme.metrics.card_gap,
                parent=self,
            )
        )
        self.add_widget(card)


# --------------------------------------------------------------------- helpers


def _inline_stat(parent: QWidget, label: str, value: str) -> QWidget:
    """A label-over-value pair used under the weekly chart.

    A widget rather than a bare layout so the facts can sit in a flow row and
    wrap on a narrow window instead of running past the right-hand edge.
    """
    holder = QWidget(parent)
    column = vbox(holder, spacing=2)
    column.addWidget(caption(label, parent=holder))
    column.addWidget(secondary(value, parent=holder))
    return holder


def _week_facts(week) -> tuple[tuple[str, str], ...]:
    """The figures shown under the chart, all of them measured."""
    facts = [
        ("Total", format_duration(week.total_minutes)),
        ("Daily average", format_duration(week.average_minutes)),
        ("Active days", f"{week.active_days} of 7"),
    ]
    best = week.best_day
    if best is not None:
        facts.append(("Best day", f"{best.label} - {format_duration(best.minutes)}"))
    if week.total_distance_km:
        facts.append(("Distance", f"{week.total_distance_km:g} km"))
    return tuple(facts)


def _greeting(moment: datetime) -> str:
    hour = moment.hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


def _day_summary(snapshot: DashboardSnapshot) -> str:
    """One sentence describing today, built only from what is recorded."""
    overview = snapshot.overview
    parts: list[str] = []

    if overview.active_minutes:
        sessions = "session" if overview.activity_count == 1 else "sessions"
        parts.append(
            f"{format_duration(overview.active_minutes)} recorded across "
            f"{overview.activity_count} {sessions}"
        )
    else:
        parts.append("nothing recorded yet today")

    if overview.classes_total:
        if overview.classes_remaining:
            parts.append(
                f"{overview.classes_remaining} of {overview.classes_total} "
                "timetabled commitments still to come"
            )
        else:
            parts.append(f"all {overview.classes_total} timetabled commitments done")

    if overview.journal_written:
        parts.append("journal written")

    return _sentence(parts)


def _schedule_subtitle(snapshot: DashboardSnapshot) -> str:
    overview = snapshot.overview
    if not overview.classes_total:
        return "Nothing timetabled"
    if overview.classes_remaining:
        return f"{overview.classes_remaining} of {overview.classes_total} still to come"
    return f"All {overview.classes_total} done for today"


def _sentence(parts: list[str]) -> str:
    """Join clauses into one sentence, capitalised and full-stopped."""
    if not parts:
        return ""
    if len(parts) == 1:
        text = parts[0]
    else:
        text = ", ".join(parts[:-1]) + f", and {parts[-1]}"
    return text[0].upper() + text[1:] + "."


__all__ = ["CommandCenterPage"]
