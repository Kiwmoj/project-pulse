"""Training: the plan library, and the sessions the plans have produced.

The page renders what :class:`~pulse.services.training_service.TrainingService`
returns and nothing else. Starting a plan records an ordinary
:class:`~pulse.data.models.Activity` through the same form the Activity page
uses, so a completed session lands in the one feed and the one chart rather
than in a history of its own.

Two kinds of emptiness are distinguished, because they call for different
words: a library with no plans at all, and a filter that matches none of them.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from pulse.core.datetime_utils import format_duration, format_relative_date
from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.models import Activity, Workout, WorkoutExercise
from pulse.services.catalog import WORKOUT_FOCUSES
from pulse.services.registry import Services
from pulse.services.treadmill_service import (
    TREADMILL_TYPE,
    TreadmillOverview,
    TrendSeries,
)
from pulse.services.training_service import (
    PLAN_SORT_CHOICES,
    PlanFilter,
    PlanLibrary,
    TrainingPlan,
)
from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.plan_dialog import PlanDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.charts import TrendChart, series_caption
from pulse.ui.widgets.chip import FilterChip
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.plan_card import PlanCard
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.search_field import SearchField
from pulse.ui.widgets.section import PageHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)


#: The sections this page holds. Plans is the one it opens on.
PLANS: Final[str] = "plans"
TREADMILL: Final[str] = "treadmill"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Plans", PLANS),
    ("Treadmill", TREADMILL),
)

#: The grains the treadmill trend can be read at.
GRAIN_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Weekly", "week"),
    ("Monthly", "month"),
)


class TrainingPage(BasePage):
    """Build, keep, filter and start reusable training plans."""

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
        self._filter = PlanFilter()
        self._library: PlanLibrary | None = None
        self._overview: TreadmillOverview | None = None
        self._section: str = PLANS
        self._grain_key: str = "week"
        self._chips: list[FilterChip] = []

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        """Re-read everything on the page and redraw it."""
        self._reload_plans()
        self._reload_treadmill()

    def _reload_plans(self) -> None:
        """Re-read the library with the current filter and redraw it."""
        self._library = self._services.training.library(self._filter)
        self._render_summary(self._library)
        self._render_plans(self._library)
        self._sync_controls(self._library)

    def _reload_treadmill(self) -> None:
        """Re-read the treadmill sessions and redraw that section."""
        self._overview = self._services.treadmill.overview(
            week_start=self._services.settings.week_start()
        )
        self._render_treadmill(self._overview)

    # ------------------------------------------------------------- sections

    def _on_section(self, key: str) -> None:
        self._show_section(key)

    def _show_section(self, key: str) -> None:
        """Swap which section is on screen. Only one is ever built up."""
        self._section = key if key in {PLANS, TREADMILL} else PLANS
        plans = self._section == PLANS
        self._plans_host.setVisible(plans)
        self._treadmill_host.setVisible(not plans)
        # "Create plan" belongs to the library, not to a treadmill session.
        self._create.setVisible(plans)
        self._sections.set_current(self._section)
        if plans:
            self._sync_controls(self._library) if self._library else None
        else:
            self._describe_treadmill(self._overview)

    @property
    def section(self) -> str:
        """Which section is on screen. Used by tests and by the shell."""
        return self._section

    @property
    def library(self) -> PlanLibrary | None:
        """The library as it was last read. Used by tests and by the shell."""
        return self._library

    # --------------------------------------------------------- page scaffold

    def _build_static(self) -> None:
        """Build the parts that never change, once."""
        self._header = PageHeader(
            self.spec.title,
            eyebrow=self.spec.label,
            description="Reusable plans you can start whenever your week allows.",
            parent=self,
        )
        create = QPushButton("Create plan", self)
        create.setObjectName("PrimaryButton")
        create.setCursor(Qt.CursorShape.PointingHandCursor)
        create.clicked.connect(lambda: self.open_plan_dialog())
        self._create = create
        self._header.add_action(create)
        self.add_widget(self._header)

        picker = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        self._sections = SegmentedControl(SECTION_CHOICES, current=PLANS, parent=self)
        self._sections.changed.connect(self._on_section)
        picker.add_widget(self._sections)
        self.add_widget(picker)

        gap = self.theme.metrics.section_gap
        self._plans_host = QWidget(self)
        plans = vbox(self._plans_host, margins=0, spacing=gap)

        self._summary_host = QFrame(self._plans_host)
        self._summary_layout = vbox(self._summary_host, margins=0, spacing=0)
        plans.addWidget(self._summary_host)

        plans.addWidget(self._build_toolbar())

        self._list_host = QFrame(self._plans_host)
        self._list_layout = vbox(self._list_host, margins=0, spacing=self.theme.metrics.card_gap)
        plans.addWidget(self._list_host)
        self.add_widget(self._plans_host)

        self._treadmill_host = QWidget(self)
        self._treadmill_layout = vbox(self._treadmill_host, margins=0, spacing=gap)
        self.add_widget(self._treadmill_host)

        self.add_stretch()
        self._show_section(PLANS)

    def _build_toolbar(self) -> QWidget:
        bar = QFrame(self)
        bar.setObjectName("Toolbar")
        padding = self.theme.metrics.card_padding - 4
        layout = vbox(bar, margins=padding, spacing=11)

        self._search = SearchField(self.theme, placeholder="Search plans", parent=bar)
        self._search.setMinimumWidth(180)
        self._search.query_changed.connect(self._on_search)
        layout.addWidget(self._search)

        # The order selector, five filter chips and the clear link are wider
        # than a 1024-pixel window can give them, and a chip cannot shrink. A
        # flowing row wraps them onto a second line instead of pushing the
        # page wider than the window it is in.
        controls = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=bar)
        self._sort = SegmentedControl(PLAN_SORT_CHOICES, current="name")
        self._sort.changed.connect(self._on_sort)
        controls.add_widget(self._sort)
        layout.addWidget(controls)

        chips = FlowRow(horizontal_spacing=7, vertical_spacing=7, parent=bar)
        chips.add_widget(styled_label("TYPE", "ToolbarLabel"))
        counts = self._services.training.focus_counts()
        for info in WORKOUT_FOCUSES:
            count = counts.get(info.key, 0)
            chip = FilterChip(info.label, value=info.key, count=count or None)
            chip.setEnabled(count > 0)
            chip.setToolTip(
                f"Show only {info.label.lower()} plans"
                if count
                else f"No {info.label.lower()} plans saved yet"
            )
            chip.clicked.connect(lambda _checked=False, key=info.key: self._on_focus(key))
            chips.add_widget(chip)
            self._chips.append(chip)

        self._clear = QPushButton("Clear filters")
        self._clear.setObjectName("LinkButton")
        self._clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear.clicked.connect(self._on_clear)
        chips.add_widget(self._clear)
        layout.addWidget(chips)
        return bar

    # -------------------------------------------------------------- rendering

    def _render_summary(self, library: PlanLibrary) -> None:
        clear_layout(self._summary_layout)
        if not library.has_plans:
            return

        summary = library.summary
        tiles: list[QWidget] = [
            StatTile(
                "Plans",
                str(summary.plan_count),
                hint="Matching the filters",
                theme=self.theme,
                icon_name="training",
                parent=self,
            ),
            StatTile(
                "Exercises",
                str(summary.exercise_count) if summary.exercise_count else "-",
                hint="Across those plans",
                theme=self.theme,
                icon_name="list",
                parent=self,
            ),
            StatTile(
                "Sessions recorded",
                str(summary.sessions_recorded) if summary.sessions_recorded else "-",
                hint=f"{library.used_count} of {summary.plan_count} plans used"
                if summary.plan_count
                else None,
                theme=self.theme,
                icon_name="check-circle",
                parent=self,
            ),
            StatTile(
                "Time from plans",
                format_duration(summary.minutes_recorded)
                if summary.minutes_recorded
                else "-",
                hint=f"Last on {format_relative_date(summary.last_used)}"
                if summary.last_used
                else "Nothing recorded from a plan yet",
                theme=self.theme,
                icon_name="timer",
                parent=self,
            ),
        ]
        self._summary_layout.addWidget(
            build_responsive_grid(
                tiles,
                columns=len(tiles),
                min_item_width=180,
                gap=self.theme.metrics.grid_gap,
                parent=self,
            )
        )

    def _render_plans(self, library: PlanLibrary) -> None:
        clear_layout(self._list_layout)

        if not library.has_plans:
            self._list_layout.addWidget(self._no_plans_yet())
            return
        if library.is_empty:
            self._list_layout.addWidget(self._nothing_matches())
            return

        for plan in library.plans:
            card = PlanCard(plan, self.theme, parent=self)
            card.start_requested.connect(self._start)
            card.edit_requested.connect(self._edit)
            card.delete_requested.connect(self._delete)
            self._list_layout.addWidget(card)

    def _no_plans_yet(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "No training plans yet",
                "Build a plan once - a name, what kind of session it is, how long "
                "you aim to spend on it and the exercises in it - then start it "
                "whenever it suits your week. Each session you record from a plan "
                "goes into your activity feed and your weekly chart, and the plan "
                "shows when you last used it.",
                theme=self.theme,
                icon_name="training",
                action_text="Create your first plan",
                on_action=lambda: self.open_plan_dialog(),
                parent=self,
            )
        )
        return card

    def _nothing_matches(self) -> QWidget:
        total = self._library.total_stored if self._library else 0
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "Nothing matches these filters",
                f"You have {total} {'plan' if total == 1 else 'plans'} saved, but "
                "none of them match what you have selected.",
                theme=self.theme,
                icon_name="filter",
                action_text="Clear filters",
                on_action=self._on_clear,
                parent=self,
            )
        )
        return card

    def _sync_controls(self, library: PlanLibrary) -> None:
        for chip in self._chips:
            chip.setChecked(chip.value in library.filter.focuses)
        self._clear.setVisible(library.filter.is_narrowed)
        self._sort.set_current(library.filter.sort)

        total = library.total_stored
        if total:
            used = library.used_count
            self._header.set_description(
                f"{total} {'plan' if total == 1 else 'plans'} saved, "
                f"{used if used else 'none'} of them used so far."
            )
        else:
            self._header.set_description(
                "Reusable plans you can start whenever your week allows."
            )

    # ---------------------------------------------------- treadmill section

    def _render_treadmill(self, overview: TreadmillOverview | None) -> None:
        """Draw the treadmill section from the sessions actually recorded."""
        clear_layout(self._treadmill_layout)
        if overview is None or not overview.has_records:
            self._treadmill_layout.addWidget(self._no_treadmill_sessions())
            return

        self._treadmill_layout.addWidget(self._treadmill_figures(overview))
        records = self._treadmill_records(overview)
        if records is not None:
            self._treadmill_layout.addWidget(records)
        self._treadmill_layout.addWidget(self._treadmill_trend(overview))
        self._treadmill_layout.addWidget(self._treadmill_history(overview))

    def _no_treadmill_sessions(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "No treadmill sessions yet",
                "Record one and this fills with your own distance, speed and "
                "gradient, the figures the machine reports. A treadmill "
                "session is an activity like any other, so it also appears "
                "in your feed, your weekly chart and your search.",
                theme=self.theme,
                icon_name="treadmill",
                action_text="Record a treadmill session",
                on_action=self._record_treadmill,
                parent=card,
            )
        )
        return card

    def _treadmill_figures(self, overview: TreadmillOverview) -> QWidget:
        """Totals, each one divided out of records that exist."""
        summary = overview.summary
        speed = summary.average_speed_kmh
        tiles: list[QWidget] = [
            StatTile(
                "Sessions",
                str(summary.sessions),
                hint="Recorded on the treadmill",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Total time",
                format_duration(summary.total_minutes),
                hint=f"{format_duration(summary.average_session_minutes)} a session",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Distance",
                f"{summary.total_distance_km:g} km" if summary.total_distance_km else "-",
                hint="Where it was measured",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Average speed",
                f"{speed:.1f} km/h" if speed is not None else "-",
                hint="Across every session together",
                theme=self.theme,
                parent=self,
            ),
        ]
        return build_responsive_grid(
            tiles,
            columns=len(tiles),
            min_item_width=180,
            gap=self.theme.metrics.grid_gap,
            parent=self,
        )

    def _treadmill_records(self, overview: TreadmillOverview) -> QWidget | None:
        """Personal bests. Absent entirely when no session has set one."""
        if not overview.records:
            return None
        card = Card(
            "Personal records",
            "The best each session has set, and when",
            theme=self.theme,
            icon_name="achievements",
            parent=self,
        )
        rows = FlowRow(horizontal_spacing=24, vertical_spacing=12, parent=card)
        for record in overview.records:
            holder = QWidget(card)
            column = vbox(holder, margins=0, spacing=2)
            column.addWidget(styled_label(record.value, "PlanStatValue", parent=holder))
            column.addWidget(styled_label(record.label, "PlanStatLabel", parent=holder))
            column.addWidget(
                caption(format_relative_date(record.occurred_on), parent=holder)
            )
            rows.add_widget(holder)
        card.add_widget(rows)
        return card

    def _treadmill_trend(self, overview: TreadmillOverview) -> QWidget:
        card = Card(
            "Over time",
            "Recorded minutes per period",
            theme=self.theme,
            icon_name="analytics",
            parent=self,
        )
        picker = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=card)
        self._grain = SegmentedControl(GRAIN_CHOICES, current=self._grain_key, parent=card)
        self._grain.changed.connect(self._on_grain)
        picker.add_widget(self._grain)
        card.add_widget(picker)

        self._trend = TrendChart(self.theme, parent=card)
        card.add_widget(self._trend)
        self._trend_caption = caption("", parent=card, wrap=True)
        card.add_widget(self._trend_caption)
        self._draw_trend(overview)
        return card

    def _draw_trend(self, overview: TreadmillOverview | None) -> None:
        if overview is None:
            return
        series: TrendSeries = (
            overview.monthly if self._grain_key == "month" else overview.weekly
        )
        self._trend.set_series(series)
        self._trend_caption.setText(series_caption(series))

    def _on_grain(self, key: str) -> None:
        self._grain_key = key if key in {"week", "month"} else "week"
        self._draw_trend(self._overview)

    def _treadmill_history(self, overview: TreadmillOverview) -> QWidget:
        shown = len(overview.recent)
        total = overview.summary.sessions
        subtitle = (
            f"The {shown} most recent of {total}"
            if shown < total
            else ("Every session" if total > 1 else "The one session so far")
        )
        card = Card(
            "Sessions",
            subtitle,
            theme=self.theme,
            icon_name="treadmill",
            parent=self,
        )
        for session in overview.recent:
            row = ActivityRow(session, self.theme, show_actions=True, parent=card)
            row.edit_requested.connect(self._edit_session)
            row.delete_requested.connect(self._delete_session)
            card.add_widget(row)
        return card

    def _describe_treadmill(self, overview: TreadmillOverview | None) -> None:
        """The header line while the treadmill section is on screen."""
        if overview is None or not overview.has_records:
            self._header.set_description(
                "Treadmill sessions you record, read back the way the machine "
                "reports them."
            )
            return
        summary = overview.summary
        sentence = (
            f"{summary.sessions} "
            f"{'session' if summary.sessions == 1 else 'sessions'} recorded, "
            f"{format_duration(summary.total_minutes)} in all"
        )
        if summary.total_distance_km:
            sentence += f" over {summary.total_distance_km:g} km"
        self._header.set_description(sentence + ".")

    # -------------------------------------------------- treadmill edits

    def _record_treadmill(self) -> None:
        """Record a session, starting the form on the treadmill type."""
        dialog = ActivityDialog(self.theme, activity_type=TREADMILL_TYPE, parent=self)
        if dialog.exec():
            self._record(dialog.result_activity())

    def _edit_session(self, activity_id: int) -> None:
        session = self._services.data.activities.get(activity_id)
        if session is None:
            return
        dialog = ActivityDialog(self.theme, activity=session, parent=self)
        if not dialog.exec():
            return
        try:
            self._services.activity.update(dialog.result_activity())
        except PulseError as error:
            self._show_error("That session could not be saved", error)
            return
        self.reload()
        self.data_changed.emit()

    def _delete_session(self, activity_id: int) -> None:
        session = self._services.data.activities.get(activity_id)
        if session is None:
            return
        if not confirm(
            self.theme,
            title="Delete this session?",
            body=(
                f'"{session.title}" will be removed from your history, here '
                "and in your activity feed. This cannot be undone."
            ),
            confirm_text="Delete session",
            danger=True,
            parent=self,
        ):
            return
        try:
            self._services.activity.delete(activity_id)
        except PulseError as error:
            self._show_error("That session could not be deleted", error)
            return
        self.reload()
        self.data_changed.emit()

    # --------------------------------------------------------------- filters

    def _on_search(self, text: str) -> None:
        self._filter = self._filter.with_search(text)
        self._reload_plans()

    def _on_sort(self, sort: str) -> None:
        self._filter = self._filter.with_sort(sort)
        self._reload_plans()

    def _on_focus(self, key: str) -> None:
        self._filter = self._filter.with_focus_toggled(key)
        self._reload_plans()

    def _on_clear(self) -> None:
        self._filter = self._filter.cleared()
        self._search.clear()
        self._reload_plans()

    # ------------------------------------------------------- external entry

    def reveal_record(self, record_id: int) -> None:
        """Show one plan on its own, from a search result."""
        plan = self._services.training.plan(record_id)
        if plan is None:
            return
        self._show_section(PLANS)
        self._filter = PlanFilter(sort=self._filter.sort)
        self._search.clear()
        self._library = self._services.training.library(self._filter)
        self._sync_controls(self._library)
        self._render_summary(self._library)

        clear_layout(self._list_layout)
        heading = QFrame(self)
        layout = hbox(heading, margins=(2, 6, 2, 0), spacing=10)
        layout.addWidget(styled_label(plan.name, "FeedDayHeading", parent=heading))
        layout.addStretch(1)
        back = QPushButton("Show every plan", heading)
        back.setObjectName("LinkButton")
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.clicked.connect(self._on_clear)
        layout.addWidget(back)
        self._list_layout.addWidget(heading)

        card = PlanCard(plan, self.theme, parent=self)
        card.start_requested.connect(self._start)
        card.edit_requested.connect(self._edit)
        card.delete_requested.connect(self._delete)
        self._list_layout.addWidget(card)

    # ----------------------------------------------------------------- edits

    def open_plan_dialog(self, plan: TrainingPlan | None = None) -> None:
        """Create a plan, or edit an existing one, in the plan form."""
        dialog = PlanDialog(self.theme, plan=plan, parent=self.window())
        if dialog.exec():
            self._save(dialog.result_workout(), dialog.result_exercises())
        dialog.deleteLater()

    def _edit(self, plan_id: int) -> None:
        plan = self._services.training.plan(plan_id)
        if plan is None:
            return
        self.open_plan_dialog(plan)

    def _delete(self, plan_id: int) -> None:
        plan = self._services.training.plan(plan_id)
        if plan is None:
            return
        detail = (
            f"The {plan.exercise_count} "
            f"{'exercise' if plan.exercise_count == 1 else 'exercises'} in it go too. "
            if plan.has_exercises
            else ""
        )
        kept = (
            f"The {plan.usage.sessions} "
            f"{'session' if plan.usage.sessions == 1 else 'sessions'} you recorded "
            "from it stay in your activity history, but will no longer be linked "
            "to a plan. "
            if plan.usage.has_been_used
            else ""
        )
        if not confirm(
            self.theme,
            title="Delete this plan?",
            question=(
                f'"{plan.name}" will be removed. {detail}{kept}'
                "This cannot be undone."
            ),
            parent=self.window(),
        ):
            return
        if self._services.training.delete(plan_id):
            self.reload()
            self.data_changed.emit()

    def _save(
        self,
        workout: Workout,
        exercises: tuple[WorkoutExercise, ...],
    ) -> None:
        """Write a plan and its exercises, reporting a failure instead of losing it."""
        try:
            self._services.training.save(workout, exercises)
        except PulseError as exc:
            logger.exception("Could not save the training plan")
            self._show_error("Pulse could not save that plan", exc)
            return
        self.reload()
        self.data_changed.emit()

    # ------------------------------------------------------------- recording

    def _start(self, plan_id: int) -> None:
        """Record a session of a plan, through the ordinary activity form."""
        plan = self._services.training.plan(plan_id)
        if plan is None:
            return
        start = self._services.training.start(plan)
        if start is None:  # pragma: no cover - a stored plan always has an id
            return
        dialog = ActivityDialog(self.theme, plan=start, parent=self.window())
        if dialog.exec():
            self._record(dialog.result_activity())
        dialog.deleteLater()

    def _record(self, activity: Activity) -> None:
        """Store the session through ActivityService, like any other activity."""
        try:
            self._services.activity.add(activity)
        except PulseError as exc:
            logger.exception("Could not record the session")
            self._show_error("Pulse could not record that session", exc)
            return
        self.reload()
        self.data_changed.emit()

    def _show_error(self, title: str, error: PulseError) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning(
            self.window(),
            title,
            f"{error}\n\nYour other records have not been changed.",
        )


__all__ = ["TrainingPage"]
