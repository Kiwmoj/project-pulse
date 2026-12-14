"""The Analytics Studio: the patterns in what was recorded.

Every chart on this page is drawn from stored rows. A period with nothing in
it draws as an empty slot rather than being skipped, so a quiet fortnight
cannot be mistaken for a short one, and a section with no records behind it
says so in words instead of showing an empty axis.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QWidget

from pulse.core.datetime_utils import format_duration
from pulse.core.logging_setup import get_logger
from pulse.services.analytics_service import (
    DEFAULT_WINDOW_DAYS,
    GRAIN_CHOICES,
    WEEKS,
    AnalyticsOverview,
    Frequency,
    Milestone,
    TypeShare,
)
from pulse.services.registry import Services
from pulse.services.treadmill_service import TrendSeries
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.charts.progression_line import ProgressionChart, progression_caption
from pulse.ui.widgets.charts.trend_bars import TrendChart, series_caption
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import badge, caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import clear_layout, hbox, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.progress_meter import ProgressMeter
from pulse.ui.widgets.responsive_grid import build_responsive_grid
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.spark_bars import SparkBars
from pulse.ui.widgets.stat_tile import StatTile

logger = get_logger(__name__)

MOVEMENT: Final[str] = "movement"
TRAINING: Final[str] = "training"
STUDY: Final[str] = "study"
JOURNEY: Final[str] = "journey"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Movement", MOVEMENT),
    ("Training", TRAINING),
    ("Study", STUDY),
    ("Journey", JOURNEY),
)
SECTIONS: Final[frozenset[str]] = frozenset(key for _label, key in SECTION_CHOICES)

#: How wide a figure tile asks to be before the grid adds a column.
_TILE_WIDTH: Final[int] = 190
#: The icon used for each kind of milestone.
_MILESTONE_ICONS: Final[dict[str, str]] = {
    "journal": "journal",
    "level": "zap",
    "achievement": "achievements",
}


class AnalyticsPage(BasePage):
    """Trends, distribution, progression and the milestones behind them."""

    #: A period was clicked; the shell opens it in the activity feed.
    day_selected = Signal(object)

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
        self._overview: AnalyticsOverview | None = None
        self._section = MOVEMENT
        self._grain = WEEKS

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        self.reload()

    def reload(self) -> None:
        self._overview = self._services.analytics.overview(grain=self._grain)
        self._render(self._overview)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Analytics",
                parent=self,
            )
        )

        # Four sections and two grains do not fit on one line in a 1024-wide
        # window once the sidebar is taken out, and the page cannot scroll
        # sideways to reach them, so the row wraps.
        controls = FlowRow(horizontal_spacing=10, vertical_spacing=8, parent=self)
        self._sections = SegmentedControl(
            SECTION_CHOICES, current=self._section, parent=self
        )
        self._sections.changed.connect(self._on_section)
        self._grains = SegmentedControl(GRAIN_CHOICES, current=self._grain, parent=self)
        self._grains.changed.connect(self._on_grain)
        controls.add_widgets([self._sections, self._grains])
        self.add_widget(controls)

        self._host = QFrame(self)
        vbox(self._host, margins=0, spacing=self._theme.metrics.section_gap)
        self.add_widget(self._host)
        self.add_stretch()

    @property
    def _box(self):
        return self._host.layout()

    def _on_section(self, key: str) -> None:
        if key not in SECTIONS:  # pragma: no cover - the control offers no others
            return
        self._section = key
        # The grain only applies to the three charted sections.
        self._grains.setVisible(key != JOURNEY)
        if self._overview is not None:
            self._render(self._overview)

    def _on_grain(self, key: str) -> None:
        self._grain = key
        self.reload()

    # --------------------------------------------------------------- drawing

    def _render(self, overview: AnalyticsOverview) -> None:
        clear_layout(self._box)

        if overview.is_empty:
            self._box.addWidget(
                EmptyState(
                    "Nothing to chart yet",
                    "Analytics reads the records you have already made: "
                    "activities, training sessions, focus time and the "
                    "milestones you marked. It never estimates a figure to "
                    "fill a gap, so it stays quiet until there is something "
                    "to show.",
                    theme=self._theme,
                    icon_name="analytics",
                    parent=self._host,
                )
            )
            return

        if self._section == MOVEMENT:
            self._render_movement(overview)
        elif self._section == TRAINING:
            self._render_training(overview)
        elif self._section == STUDY:
            self._render_study(overview)
        else:
            self._render_journey(overview)

    # ------------------------------------------------------------- movement

    def _render_movement(self, overview: AnalyticsOverview) -> None:
        if not overview.has_movement:
            self._box.addWidget(
                self._nothing_here(
                    "No activity in this range",
                    "Record a walk, a run or a session and the trend fills in "
                    "from the day you record it.",
                )
            )
            return

        self._box.addWidget(
            self._trend_card(
                "Activity over time", overview.movement, icon="activity"
            )
        )
        self._box.addWidget(self._figures(overview))
        if overview.distribution:
            self._box.addWidget(self._distribution_card(overview.distribution))
        self._box.addWidget(self._frequency_card(overview.frequency))
        if not overview.distance.is_empty:
            self._box.addWidget(
                self._trend_card(
                    "Walking, cycling and running",
                    overview.distance,
                    icon="route",
                    extra=f"{overview.distance.total_distance_km:g} km in total",
                )
            )

    def _figures(self, overview: AnalyticsOverview) -> QWidget:
        series = overview.movement
        tiles = [
            StatTile(
                "Recorded",
                format_duration(series.total_minutes),
                theme=self._theme,
                icon_name="clock",
                parent=self._host,
            ),
            StatTile(
                "Sessions",
                str(sum(point.sessions for point in series.points)),
                theme=self._theme,
                icon_name="activity",
                parent=self._host,
            ),
            StatTile(
                "Busiest" if series.grain == WEEKS else "Busiest month",
                format_duration(series.peak_minutes),
                theme=self._theme,
                icon_name="flame",
                parent=self._host,
            ),
            StatTile(
                "Weeks with something" if series.grain == WEEKS else "Months with something",
                f"{series.active_periods} of {len(series.points)}",
                theme=self._theme,
                icon_name="calendar-days",
                parent=self._host,
            ),
        ]
        return build_responsive_grid(
            tiles, columns=4, min_item_width=_TILE_WIDTH, gap=14, parent=self._host
        )

    def _distribution_card(self, shares: tuple[TypeShare, ...]) -> Card:
        card = Card(
            "What the time went on",
            f"The last {DEFAULT_WINDOW_DAYS} days",
            theme=self._theme,
            icon_name="layers",
            parent=self._host,
        )
        for share in shares:
            row = vbox(spacing=3)
            heading = hbox(spacing=8)
            heading.addWidget(styled_label(share.label, "RowTitle", parent=card))
            heading.addStretch(1)
            heading.addWidget(badge(share.percent_label, parent=card))
            row.addLayout(heading)

            meter = ProgressMeter(self._theme, thickness=6, parent=card)
            meter.set_fraction(share.fraction)
            row.addWidget(meter)
            row.addWidget(caption(share.detail, parent=card))
            card.add_layout(row)
        card.add_widget(
            caption(
                "Shares are of recorded minutes in this window, and nothing "
                "else: a type you have not recorded does not appear.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _frequency_card(self, frequency: Frequency) -> Card:
        card = Card(
            "How often, and when",
            frequency.summary,
            theme=self._theme,
            icon_name="calendar-days",
            parent=self._host,
        )
        bars = SparkBars(self._theme, parent=card)
        bars.set_values(tuple((day.label, day.sessions) for day in frequency.days))
        card.add_widget(bars)
        for day in frequency.days:
            if day.is_empty:
                continue
            times = "session" if day.sessions == 1 else "sessions"
            card.add_widget(
                InfoRow(
                    day.label,
                    meta=f"{day.sessions} {times}",
                    trailing=format_duration(day.minutes),
                    theme=self._theme,
                    icon_name="dot-grid",
                    parent=card,
                )
            )
        return card

    # ------------------------------------------------------------- training

    def _render_training(self, overview: AnalyticsOverview) -> None:
        if not overview.has_training and not overview.progressions:
            self._box.addWidget(
                self._nothing_here(
                    "No training logged in this range",
                    "Log a session against a plan and its history, and the "
                    "progression of each movement in it, appear here.",
                )
            )
            return

        if overview.has_training:
            self._box.addWidget(
                self._trend_card(
                    "Training sessions", overview.training, icon="training"
                )
            )

        if overview.progressions:
            self._box.addWidget(
                SectionHeader(
                    "Movement by movement",
                    hint="The ones you have logged most",
                    parent=self._host,
                )
            )
            for progression in overview.progressions:
                card = Card(
                    progression.exercise.name,
                    progression_caption(progression),
                    theme=self._theme,
                    icon_name="training",
                    parent=self._host,
                )
                chart = ProgressionChart(self._theme, parent=card)
                chart.set_progression(progression)
                card.add_widget(chart)
                if not progression.has_weights:
                    card.add_widget(
                        caption(
                            "No weights were logged for this one, so the line "
                            "follows the sets rather than the load.",
                            parent=card,
                            wrap=True,
                        )
                    )
                self._box.addWidget(card)

    # ---------------------------------------------------------------- study

    def _render_study(self, overview: AnalyticsOverview) -> None:
        if not overview.has_study:
            self._box.addWidget(
                self._nothing_here(
                    "No focus sessions in this range",
                    "The Study page's clock records what it measures. Nothing "
                    "here is entered by hand, so the chart stays empty until "
                    "a session has run.",
                )
            )
            return

        self._box.addWidget(
            self._trend_card("Focus time", overview.study, icon="timer")
        )
        card = Card(
            "What this does not do",
            "Study time earns nothing",
            theme=self._theme,
            icon_name="info",
            parent=self._host,
        )
        card.add_widget(
            secondary(
                "Focus time is charted because it is worth seeing, not because "
                "more of it is better. There is no study streak, no points for "
                "studying, and no target here you can fall behind.",
                parent=card,
                wrap=True,
            )
        )
        self._box.addWidget(card)

    # -------------------------------------------------------------- journey

    def _render_journey(self, overview: AnalyticsOverview) -> None:
        if not overview.milestones:
            self._box.addWidget(
                self._nothing_here(
                    "No milestones yet",
                    "Levels, achievements and the entries you mark as "
                    "milestones in your journal appear here, newest first.",
                )
            )
            return

        card = Card(
            "Milestones",
            f"{len(overview.milestones)} so far",
            theme=self._theme,
            icon_name="sparkle",
            parent=self._host,
        )
        for milestone in overview.milestones:
            card.add_widget(self._milestone_row(milestone, card))
        card.add_widget(
            caption(
                "Each one is dated from the record that produced it, and says "
                "which record that was.",
                parent=card,
                wrap=True,
            )
        )
        self._box.addWidget(card)

    def _milestone_row(self, milestone: Milestone, parent: QWidget) -> InfoRow:
        return InfoRow(
            milestone.title,
            meta=f"{milestone.when_label} - {milestone.detail}",
            theme=self._theme,
            icon_name=_MILESTONE_ICONS.get(milestone.kind, "sparkle"),
            parent=parent,
        )

    # --------------------------------------------------------------- pieces

    def _trend_card(
        self,
        title: str,
        series: TrendSeries,
        *,
        icon: str,
        extra: str | None = None,
    ) -> Card:
        card = Card(
            title,
            series_caption(series),
            theme=self._theme,
            icon_name=icon,
            parent=self._host,
        )
        chart = TrendChart(self._theme, parent=card)
        chart.set_series(series)
        chart.period_selected.connect(self._on_period)
        card.add_widget(chart)
        if extra:
            card.add_widget(caption(extra, parent=card))
        card.add_widget(
            caption(
                "A period with nothing recorded is drawn empty rather than "
                "skipped.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _nothing_here(self, title: str, body: str) -> EmptyState:
        return EmptyState(
            title,
            body,
            theme=self._theme,
            icon_name="analytics",
            parent=self._host,
        )

    def _on_period(self, point: object) -> None:
        start = getattr(point, "start", None)
        if start is not None:
            self.day_selected.emit(start)
