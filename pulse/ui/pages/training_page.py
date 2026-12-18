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

from datetime import date
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QMessageBox, QPushButton, QWidget

from pulse.core.datetime_utils import format_duration, format_relative_date
from pulse.core.errors import DuplicateRecordError, PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.library import install_library
from pulse.data.models import Activity, Exercise, Workout, WorkoutExercise
from pulse.services.catalog import MUSCLE_GROUPS, WORKOUT_FOCUSES
from pulse.services.registry import Services
from pulse.services.strength_service import (
    CATALOGUE_SORT_CHOICES,
    Catalogue,
    CatalogueEntry,
    CatalogueFilter,
    LoggedSession,
)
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
from pulse.ui.dialogs.catalogue_dialog import CatalogueDialog
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.plan_dialog import PlanDialog
from pulse.ui.dialogs.session_dialog import SessionDialog
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.charts import (
    ProgressionChart,
    TrendChart,
    progression_caption,
    series_caption,
)
from pulse.ui.widgets.chip import FilterChip
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.icon_button import IconButton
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
STRENGTH: Final[str] = "strength"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Plans", PLANS),
    ("Treadmill", TREADMILL),
    ("Strength", STRENGTH),
)
SECTIONS: Final[frozenset[str]] = frozenset({PLANS, TREADMILL, STRENGTH})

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
        self._catalogue: Catalogue | None = None
        self._catalogue_filter = CatalogueFilter()
        self._focus_entry_id: int | None = None
        self._group_chips: list[FilterChip] = []
        self._chips: list[FilterChip] = []

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        # Redrawing the library is real work once there are years of records, and
        # coming back to a page nobody has written to since is the common
        # case, so it is only redrawn when something has changed.
        if self.records_changed_since_drawn(self._services.data.db.revision):
            self.reload()

    def reload(self) -> None:
        """Re-read everything on the page and redraw it."""
        self._reload_plans()
        self._reload_treadmill()
        self._reload_strength()
        self.mark_drawn(self._services.data.db.revision)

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

    def _reload_strength(self) -> None:
        """Re-read the exercise catalogue and the set log, and redraw."""
        self._catalogue = self._services.strength.catalogue(self._catalogue_filter)
        self._render_strength(self._catalogue)

    # ------------------------------------------------------------- sections

    def _on_section(self, key: str) -> None:
        self._show_section(key)

    def _show_section(self, key: str) -> None:
        """Swap which section is on screen. Only one is ever built up."""
        self._section = key if key in SECTIONS else PLANS
        self._plans_host.setVisible(self._section == PLANS)
        self._treadmill_host.setVisible(self._section == TREADMILL)
        self._strength_host.setVisible(self._section == STRENGTH)
        # "Create plan" belongs to the library, not to a recorded session.
        self._create.setVisible(self._section == PLANS)
        self._sections.set_current(self._section)

        if self._section == PLANS and self._library is not None:
            self._sync_controls(self._library)
        elif self._section == TREADMILL:
            self._describe_treadmill(self._overview)
        elif self._section == STRENGTH:
            self._describe_strength(self._catalogue)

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
            shell=self.spec,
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

        self._plans_toolbar = self._build_toolbar()
        plans.addWidget(self._plans_toolbar)

        self._list_host = QFrame(self._plans_host)
        self._list_layout = vbox(self._list_host, margins=0, spacing=self.theme.metrics.card_gap)
        plans.addWidget(self._list_host)
        self.add_widget(self._plans_host)

        self._treadmill_host = QWidget(self)
        self._treadmill_layout = vbox(self._treadmill_host, margins=0, spacing=gap)
        self.add_widget(self._treadmill_host)

        self._strength_host = QWidget(self)
        self._strength_layout = vbox(self._strength_host, margins=0, spacing=gap)

        self._strength_figures_host = QFrame(self._strength_host)
        self._strength_figures_layout = vbox(
            self._strength_figures_host, margins=0, spacing=0
        )
        self._strength_layout.addWidget(self._strength_figures_host)

        self._strength_actions = self._build_strength_actions()
        self._strength_layout.addWidget(self._strength_actions)

        # Built once, not on every reload: rebuilding it would destroy the
        # search box the student is typing into.
        self._strength_toolbar = self._build_catalogue_toolbar()
        self._strength_layout.addWidget(self._strength_toolbar)

        self._strength_body = QFrame(self._strength_host)
        self._strength_body_layout = vbox(
            self._strength_body, margins=0, spacing=self.theme.metrics.card_gap
        )
        self._strength_layout.addWidget(self._strength_body)
        self.add_widget(self._strength_host)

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
                str(summary.exercise_count),
                hint="Across those plans",
                theme=self.theme,
                icon_name="list",
                parent=self,
            ),
            StatTile(
                "Sessions recorded",
                str(summary.sessions_recorded),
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
                else "0 min",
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

        # A search box, five sort options and five filter chips above the
        # words "No training plans yet" is a lot of machinery for sorting
        # nothing. The Strength tab already hid its toolbar in this case;
        # this one did not.
        #
        # The distinction matters: no plans *at all* means there is nothing
        # to filter, so the toolbar goes. A filter that happens to match
        # nothing is the opposite case - the toolbar is exactly what they
        # need to undo it, so it stays.
        self._plans_toolbar.setVisible(library.has_plans)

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
                extra_action_text="Add the starter library",
                on_extra_action=self._install_library,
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
                f"{summary.total_distance_km:g} km" if summary.total_distance_km else "0 km",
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
            question=(
                f'"{session.title}" will be removed from your history, here '
                "and in your activity feed. This cannot be undone."
            ),
            confirm_text="Delete session",
            parent=self.window(),
        ):
            return
        try:
            self._services.activity.delete(activity_id)
        except PulseError as error:
            self._show_error("That session could not be deleted", error)
            return
        self.reload()
        self.data_changed.emit()

    # ----------------------------------------------------- strength section

    def _render_strength(self, catalogue: Catalogue | None) -> None:
        """Draw the strength lab from the catalogue and the set log."""
        clear_layout(self._strength_figures_layout)
        clear_layout(self._strength_body_layout)
        if catalogue is None:
            return

        nothing_at_all = catalogue.is_empty and not catalogue.summary.has_records
        self._strength_actions.setVisible(not nothing_at_all)
        self._strength_toolbar.setVisible(not nothing_at_all)
        if nothing_at_all:
            self._strength_body_layout.addWidget(self._no_strength_yet())
            return

        self._strength_figures_layout.addWidget(self._strength_figures(catalogue))
        self._sync_catalogue_controls(catalogue)
        self._strength_body_layout.addWidget(self._catalogue_card(catalogue))

        progression = self._strength_progression(catalogue)
        if progression is not None:
            self._strength_body_layout.addWidget(progression)

        sessions = self._services.strength.sessions()
        if sessions:
            self._strength_body_layout.addWidget(self._strength_sessions(sessions))

    def _no_strength_yet(self) -> QWidget:
        card = Card(theme=self.theme, parent=self)
        card.add_widget(
            EmptyState(
                "Nothing in the strength lab yet",
                "Name the movements you do once, then log what you actually "
                "lifted each session - the sets, the reps and the weight. "
                "Those logs are what the progression chart reads; nothing is "
                "estimated from a plan.",
                theme=self.theme,
                icon_name="training",
                bullets=(
                    "An exercise named once can be used by every plan",
                    "A session is recorded as an ordinary activity",
                    "A rest timer runs while you log",
                ),
                action_text="Add your first exercise",
                on_action=self._add_exercise,
                extra_action_text="Add the starter library",
                on_extra_action=self._install_library,
                parent=card,
            )
        )
        return card

    def _strength_figures(self, catalogue: Catalogue) -> QWidget:
        summary = catalogue.summary
        tiles: list[QWidget] = [
            StatTile(
                "Exercises",
                str(summary.exercises),
                hint="In your catalogue",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Sessions",
                str(summary.sessions) if summary.sessions else "-",
                hint="With sets logged",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Sets",
                str(summary.sets) if summary.sets else "-",
                hint="Logged in all",
                theme=self.theme,
                parent=self,
            ),
            StatTile(
                "Weight moved",
                f"{summary.volume_kg:g} kg" if summary.volume_kg else "-",
                hint="Where reps and weight were both recorded",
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

    def _build_strength_actions(self) -> QWidget:
        host = QFrame(self._strength_host)
        row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=host)
        vbox(host, margins=0, spacing=0).addWidget(row)

        log = QPushButton("Log a session", host)
        log.setObjectName("PrimaryButton")
        log.setCursor(Qt.CursorShape.PointingHandCursor)
        log.clicked.connect(lambda: self._log_session())
        row.add_widget(log)

        add = QPushButton("Add exercise", host)
        add.setObjectName("GhostButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_exercise)
        row.add_widget(add)
        return host

    def _build_catalogue_toolbar(self) -> QWidget:
        bar = QFrame(self._strength_host)
        bar.setObjectName("Toolbar")
        padding = self.theme.metrics.card_padding - 4
        layout = vbox(bar, margins=padding, spacing=11)

        self._catalogue_search = SearchField(
            self.theme, placeholder="Search exercises", parent=bar
        )
        self._catalogue_search.setMinimumWidth(180)
        self._catalogue_search.query_changed.connect(self._on_catalogue_search)
        layout.addWidget(self._catalogue_search)

        controls = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=bar)
        self._catalogue_sort = SegmentedControl(
            CATALOGUE_SORT_CHOICES, current="name", parent=bar
        )
        self._catalogue_sort.changed.connect(self._on_catalogue_sort)
        controls.add_widget(self._catalogue_sort)
        layout.addWidget(controls)

        chips = FlowRow(horizontal_spacing=7, vertical_spacing=7, parent=bar)
        chips.add_widget(styled_label("WORKS", "ToolbarLabel"))
        for info in MUSCLE_GROUPS:
            chip = FilterChip(info.label, value=info.key)
            chip.setToolTip(f"Show only {info.label.lower()} exercises")
            chip.clicked.connect(
                lambda _checked=False, key=info.key: self._on_catalogue_group(key)
            )
            chips.add_widget(chip)
            self._group_chips.append(chip)

        self._catalogue_clear = QPushButton("Clear filters")
        self._catalogue_clear.setObjectName("LinkButton")
        self._catalogue_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._catalogue_clear.clicked.connect(self._on_catalogue_clear)
        chips.add_widget(self._catalogue_clear)
        layout.addWidget(chips)
        return bar

    def _sync_catalogue_controls(self, catalogue: Catalogue) -> None:
        """Bring the static toolbar back in step with what was just read."""
        counts = self._services.strength.group_counts()
        for chip in self._group_chips:
            count = counts.get(chip.value, 0)
            chip.set_count(count or None)
            chip.setEnabled(count > 0 or chip.value in catalogue.filter.groups)
            chip.setChecked(chip.value in catalogue.filter.groups)
        self._catalogue_clear.setVisible(catalogue.filter.is_narrowed)
        self._catalogue_sort.set_current(catalogue.filter.sort)

    def _catalogue_card(self, catalogue: Catalogue) -> QWidget:
        if not catalogue.has_entries:
            card = Card(theme=self.theme, parent=self)
            card.add_widget(
                EmptyState(
                    "Nothing matches these filters",
                    f"You have {catalogue.total_stored} "
                    f"{'exercise' if catalogue.total_stored == 1 else 'exercises'} "
                    "saved, but none of them match what you have selected.",
                    theme=self.theme,
                    icon_name="filter",
                    action_text="Clear filters",
                    on_action=self._on_catalogue_clear,
                    parent=card,
                )
            )
            return card

        shown = len(catalogue.entries)
        card = Card(
            "Exercises",
            f"{shown} of {catalogue.total_stored}"
            if shown < catalogue.total_stored
            else ("One movement" if shown == 1 else f"{shown} movements"),
            theme=self.theme,
            icon_name="list",
            parent=self,
        )
        for entry in catalogue.entries:
            card.add_widget(self._catalogue_row(entry, parent=card))
        return card

    def _catalogue_row(self, entry: CatalogueEntry, *, parent: QWidget) -> QWidget:
        row = QFrame(parent)
        row.setObjectName("ExerciseRow")
        layout = hbox(row, margins=(12, 9, 12, 9), spacing=10)

        words = QWidget(row)
        words.setMinimumWidth(200)
        column = vbox(words, margins=0, spacing=2)
        column.addWidget(styled_label(entry.name, "ExerciseName", parent=words))

        detail = entry.group_label
        if entry.equipment:
            detail += f"  -  {entry.equipment}"
        column.addWidget(styled_label(detail, "CatalogueGroup", parent=words))
        layout.addWidget(words, 1)

        figures = FlowRow(horizontal_spacing=16, vertical_spacing=4, parent=row)
        figures.yield_width_to_neighbours()
        usage = entry.usage
        if usage.has_been_used:
            figures.add_widget(
                _figure(str(usage.sets), "Sets", self.theme, parent=figures)
            )
            if usage.heaviest_kg is not None:
                figures.add_widget(
                    _figure(
                        f"{usage.heaviest_kg:g} kg", "Heaviest", self.theme, parent=figures
                    )
                )
            if usage.last_used is not None:
                figures.add_widget(
                    _figure(
                        format_relative_date(usage.last_used),
                        "Last",
                        self.theme,
                        parent=figures,
                    )
                )
        else:
            figures.add_widget(
                styled_label("Not logged yet", "ExerciseNote", parent=figures)
            )
        layout.addWidget(figures, 0, Qt.AlignmentFlag.AlignTop)

        if entry.id is not None and usage.has_been_used:
            chart = IconButton(
                "analytics",
                self.theme,
                tooltip=f"Show how {entry.name} has gone",
                parent=row,
            )
            chart.clicked.connect(
                lambda _checked=False, entry_id=entry.id: self._show_progression(entry_id)
            )
            layout.addWidget(chart)

        edit = IconButton(
            "edit", self.theme, tooltip=f"Edit {entry.name}", parent=row
        )
        edit.clicked.connect(
            lambda _checked=False, entry_id=entry.id: self._edit_exercise(entry_id)
        )
        layout.addWidget(edit)

        remove = IconButton(
            "trash",
            self.theme,
            tooltip=f"Remove {entry.name} from the catalogue",
            danger=True,
            parent=row,
        )
        remove.clicked.connect(
            lambda _checked=False, entry_id=entry.id: self._delete_exercise(entry_id)
        )
        layout.addWidget(remove)
        return row

    def _strength_progression(self, catalogue: Catalogue) -> QWidget | None:
        """The chart for whichever movement is in focus, if any has been logged."""
        used = [entry for entry in catalogue.entries if entry.usage.has_been_used]
        if not used:
            return None
        # Whichever movement the student asked to see, and failing that the
        # one there is most of: the movement that happens to come first
        # alphabetically is rarely the one worth opening on.
        chosen = next(
            (entry for entry in used if entry.id == self._focus_entry_id),
            max(used, key=_most_logged),
        )
        if chosen.id is None:
            return None
        progression = self._services.strength.progression(chosen.id)
        if progression is None or progression.is_empty:
            return None

        card = Card(
            f"{chosen.name} over time",
            "The heaviest set of each day it was logged",
            theme=self.theme,
            icon_name="analytics",
            parent=self,
        )
        if progression.has_weights:
            chart = ProgressionChart(self.theme, parent=card)
            chart.set_progression(progression)
            card.add_widget(chart)
        card.add_widget(caption(progression_caption(progression), parent=card, wrap=True))
        return card

    def _strength_sessions(self, sessions: tuple[LoggedSession, ...]) -> QWidget:
        card = Card(
            "Logged sessions",
            "The most recent, with what was done in them",
            theme=self.theme,
            icon_name="clipboard-check",
            parent=self,
        )
        for logged in sessions:
            card.add_widget(self._session_row(logged, parent=card))
        return card

    def _session_row(self, logged: LoggedSession, *, parent: QWidget) -> QWidget:
        row = QFrame(parent)
        row.setObjectName("ExerciseRow")
        layout = hbox(row, margins=(12, 9, 12, 9), spacing=10)

        words = QWidget(row)
        words.setMinimumWidth(220)
        column = vbox(words, margins=0, spacing=2)
        column.addWidget(
            styled_label(logged.activity.title, "ExerciseName", parent=words)
        )
        detail = (
            f"{format_relative_date(logged.activity.occurred_on)}"
            f"  -  {', '.join(logged.exercise_names)}"
        )
        column.addWidget(styled_label(detail, "ExerciseDetail", parent=words, wrap=True))
        layout.addWidget(words, 1)

        figures = FlowRow(horizontal_spacing=16, vertical_spacing=4, parent=row)
        figures.yield_width_to_neighbours()
        figures.add_widget(
            _figure(str(logged.set_count), "Sets", self.theme, parent=figures)
        )
        if logged.volume_kg is not None:
            figures.add_widget(
                _figure(f"{logged.volume_kg:g} kg", "Moved", self.theme, parent=figures)
            )
        layout.addWidget(figures, 0, Qt.AlignmentFlag.AlignTop)

        edit = IconButton(
            "edit", self.theme, tooltip="Edit this session", parent=row
        )
        edit.clicked.connect(
            lambda _checked=False, logged_id=logged.activity.id: self._edit_logged(logged_id)
        )
        layout.addWidget(edit)
        return row

    def _describe_strength(self, catalogue: Catalogue | None) -> None:
        if catalogue is None or not catalogue.summary.has_records:
            self._header.set_description(
                "Name the movements you do, and log what you actually lifted."
            )
            return
        summary = catalogue.summary
        sentence = (
            f"{summary.sets} {'set' if summary.sets == 1 else 'sets'} logged "
            f"across {summary.sessions} "
            f"{'session' if summary.sessions == 1 else 'sessions'}"
        )
        if summary.volume_kg:
            sentence += f", {summary.volume_kg:g} kg moved in all"
        self._header.set_description(sentence + ".")

    # ----------------------------------------------- strength filters

    def _on_catalogue_search(self, text: str) -> None:
        self._catalogue_filter = self._catalogue_filter.with_search(text)
        self._reload_strength()

    def _on_catalogue_sort(self, sort: str) -> None:
        self._catalogue_filter = self._catalogue_filter.with_sort(sort)
        self._reload_strength()

    def _on_catalogue_group(self, key: str) -> None:
        self._catalogue_filter = self._catalogue_filter.with_group_toggled(key)
        self._reload_strength()

    def _on_catalogue_clear(self) -> None:
        self._catalogue_filter = self._catalogue_filter.cleared()
        self._catalogue_search.clear()
        self._reload_strength()

    def _show_progression(self, entry_id: int) -> None:
        self._focus_entry_id = entry_id
        self._reload_strength()

    # ------------------------------------------------- strength edits

    def _install_library(self) -> None:
        """Write the movements and plans Pulse ships with into this database.

        Nothing of the student's is touched: a name that is already here is
        left exactly as it is, so this can be pressed twice without making
        a mess, and a movement they renamed stays renamed.
        """
        result = install_library(self._services.data)
        QMessageBox.information(self, "Starter library", result.summary)
        if result.added_anything:
            self.reload()
            self.data_changed.emit()

    def _add_exercise(self) -> None:
        self._open_catalogue_dialog(None)

    def _edit_exercise(self, entry_id: int) -> None:
        entry = self._services.strength.entry(entry_id)
        if entry is not None:
            self._open_catalogue_dialog(entry.exercise)

    def _open_catalogue_dialog(self, exercise: Exercise | None) -> None:
        dialog = CatalogueDialog(self.theme, exercise=exercise, parent=self)
        while dialog.exec():
            try:
                self._services.strength.save_exercise(dialog.result_exercise())
            except DuplicateRecordError as clash:
                dialog.show_name_problem(str(clash))
                continue
            except PulseError as error:
                self._show_error("That exercise could not be saved", error)
                return
            self._reload_strength()
            self.data_changed.emit()
            return

    def _delete_exercise(self, entry_id: int) -> None:
        entry = self._services.strength.entry(entry_id)
        if entry is None:
            return
        logged = entry.usage.sets
        body = f'"{entry.name}" will be removed from your exercises.'
        if logged:
            body += (
                f" The {logged} {'set' if logged == 1 else 'sets'} you have "
                "already logged stay in your history; they simply stop "
                "pointing at a catalogue entry."
            )
        if not confirm(
            self.theme,
            title="Remove this exercise?",
            question=body,
            confirm_text="Remove exercise",
            parent=self.window(),
        ):
            return
        try:
            self._services.strength.delete_exercise(entry_id)
        except PulseError as error:
            self._show_error("That exercise could not be removed", error)
            return
        if self._focus_entry_id == entry_id:
            self._focus_entry_id = None
        self._reload_strength()
        self.data_changed.emit()

    def _log_session(self, plan: TrainingPlan | None = None) -> None:
        dialog = SessionDialog(
            self.theme,
            plan=plan,
            catalogue=self._services.data.exercises.list_all(),
            parent=self,
        )
        if not dialog.exec():
            return
        self._save_session(dialog)

    def _edit_logged(self, activity_id: int) -> None:
        logged = self._services.strength.session_for(activity_id)
        if logged is None:
            return
        dialog = SessionDialog(
            self.theme,
            session=logged,
            catalogue=self._services.data.exercises.list_all(),
            parent=self,
        )
        if not dialog.exec():
            return
        self._save_session(dialog)

    def _save_session(self, dialog: SessionDialog) -> None:
        try:
            self._services.strength.log_session(
                dialog.result_activity(), dialog.result_sets()
            )
        except PulseError as error:
            self._show_error("That session could not be saved", error)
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
        """Record a session of a plan.

        A plan with exercises on it opens the session logger, so the sets can
        be written down as they are done; a plan that only names a duration
        opens the ordinary activity form, because there would be nothing to
        log. Either way one activity is recorded, through the same service.
        """
        plan = self._services.training.plan(plan_id)
        if plan is None:
            return
        if plan.has_exercises:
            self._log_session(plan)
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


def _figure(value: str, label: str, theme: ThemeManager, *, parent: QWidget) -> QWidget:
    """A value over its label, used along the right of a catalogue row."""
    holder = QWidget(parent)
    column = vbox(holder, margins=0, spacing=1)
    column.addWidget(styled_label(value, "PlanStatValue", parent=holder))
    column.addWidget(styled_label(label, "PlanStatLabel", parent=holder))
    return holder


def _most_logged(entry: CatalogueEntry) -> tuple[int, date]:
    """Sort key: the most sets, and the most recent of those if it is a tie."""
    return (entry.usage.sets, entry.usage.last_used or date.min)
