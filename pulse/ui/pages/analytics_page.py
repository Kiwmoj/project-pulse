"""The Analytics Studio: the patterns in what was recorded.

Every chart on this page is drawn from stored rows. A period with nothing in
it draws as an empty slot rather than being skipped, so a quiet fortnight
cannot be mistaken for a short one, and a section with no records behind it
says so in words instead of showing an empty axis.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QMessageBox,
    QPushButton,
    QWidget,
)

from pulse.core.datetime_utils import format_duration
from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.services.analytics_service import (
    DEFAULT_WINDOW_DAYS,
    GRAIN_CHOICES,
    WEEKS,
    AnalyticsOverview,
    Frequency,
    TypeShare,
)
from pulse.services.journey_service import (
    KIND_LABELS,
    PERIOD_CHOICES,
    ALL_TIME,
    JourneyEvent,
    JourneyOverview,
    PersonalRecord,
)
from pulse.services.registry import Services
from pulse.services.report_service import WeeklyReport
from pulse.services.treadmill_service import TrendSeries
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.export import write_report_pdf, write_text
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.charts.progression_line import ProgressionChart, progression_caption
from pulse.ui.widgets.charts.trend_bars import TrendChart, series_caption
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.chip import FilterChip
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
RECORDS: Final[str] = "records"
REPORT: Final[str] = "report"
SECTION_CHOICES: Final[tuple[tuple[str, str], ...]] = (
    ("Movement", MOVEMENT),
    ("Training", TRAINING),
    ("Study", STUDY),
    ("Journey", JOURNEY),
    ("Records", RECORDS),
    ("Report", REPORT),
)
SECTIONS: Final[frozenset[str]] = frozenset(key for _label, key in SECTION_CHOICES)

#: How wide a figure tile asks to be before the grid adds a column.
_TILE_WIDTH: Final[int] = 190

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
        self._journey: JourneyOverview | None = None
        self._report: WeeklyReport | None = None
        self._weeks_back = 0
        self._kinds: set[str] = set()
        self._period = ALL_TIME

        self._build_static()
        self.reload()

    # ----------------------------------------------------------- shell hooks

    def on_show(self) -> None:
        # Redrawing the charts is real work once there are years of records, and
        # coming back to a page nobody has written to since is the common
        # case, so it is only redrawn when something has changed.
        if self.records_changed_since_drawn(self._services.data.db.revision):
            self.reload()

    def reload(self) -> None:
        self._overview = self._services.analytics.overview(grain=self._grain)
        self._journey = self._services.journey.overview(
            kinds=self._kinds or None, period=self._period
        )
        self._report = self._services.reports.build(weeks_back=self._weeks_back)
        self._fill_weeks()
        self._render(self._overview)
        self.mark_drawn(self._services.data.db.revision)

    # -------------------------------------------------------------- scaffold

    def _build_static(self) -> None:
        self.add_widget(
            PageHeader(
                self._spec.title,
                description=self._spec.subtitle,
                eyebrow="Analytics",
                shell=self._spec,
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
        self._periods = SegmentedControl(
            PERIOD_CHOICES, current=self._period, parent=self
        )
        self._periods.changed.connect(self._on_period)
        self._periods.setVisible(False)
        self._weeks = QComboBox(self)
        self._weeks.setVisible(False)
        self._weeks.currentIndexChanged.connect(self._on_week)
        controls.add_widgets([self._sections, self._grains, self._periods, self._weeks])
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
        # The grain only applies to the charted sections.
        self._grains.setVisible(key in {MOVEMENT, TRAINING, STUDY})
        self._periods.setVisible(key == JOURNEY)
        self._weeks.setVisible(key == REPORT)
        if self._overview is not None:
            self._render(self._overview)

    def _on_grain(self, key: str) -> None:
        self._grain = key
        self.reload()

    def _fill_weeks(self) -> None:
        """Keep the week picker in step without firing a reload."""
        choices = self._services.reports.recent_weeks()
        if [self._weeks.itemText(i) for i in range(self._weeks.count())] == [
            label for label, _key in choices
        ]:
            return
        self._weeks.blockSignals(True)
        self._weeks.clear()
        for label, key in choices:
            self._weeks.addItem(label, key)
        self._weeks.setCurrentIndex(min(self._weeks_back, self._weeks.count() - 1))
        self._weeks.blockSignals(False)

    def _on_week(self, index: int) -> None:
        key = self._weeks.itemData(index)
        self._weeks_back = int(key) if key is not None else 0
        self.reload()

    def _on_period(self, key: str) -> None:
        self._period = key
        self.reload()

    def _toggle_kind(self, kind: str) -> None:
        if kind in self._kinds:
            self._kinds.discard(kind)
        else:
            self._kinds.add(kind)
        self.reload()

    def _clear_kinds(self) -> None:
        self._kinds.clear()
        self._period = ALL_TIME
        self._periods.set_current(ALL_TIME, notify=False)
        self.reload()

    # --------------------------------------------------------------- drawing

    def _render(self, overview: AnalyticsOverview) -> None:
        clear_layout(self._box)

        # The journey and the records read the database for themselves, and
        # have their own words for an empty one; this is the charted sections'.
        if overview.is_empty and self._section in {MOVEMENT, TRAINING, STUDY}:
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
        elif self._section == JOURNEY:
            self._render_journey()
        elif self._section == RECORDS:
            self._render_records()
        else:
            self._render_report()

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

    def _render_journey(self) -> None:
        journey = self._journey
        if journey is None or journey.is_empty:
            self._box.addWidget(
                self._nothing_here(
                    "Nothing to show yet",
                    "The journey lists what you have done, in order: sessions, "
                    "training, focus time, achievements, quests, journal "
                    "entries and levels. It fills in as you record them.",
                )
            )
            return

        self._box.addWidget(self._journey_filters(journey))

        if journey.filtered_out:
            self._box.addWidget(
                EmptyState(
                    "Nothing matches those filters",
                    f"There are {journey.total_events} entries in your journey. "
                    "None of them are in this range and category.",
                    theme=self._theme,
                    icon_name="search",
                    action_text="Clear the filters",
                    on_action=self._clear_kinds,
                    parent=self._host,
                )
            )
            return

        for month in journey.months:
            card = Card(
                month.label,
                month.summary,
                theme=self._theme,
                icon_name="calendar-days",
                parent=self._host,
            )
            for event in month.events:
                card.add_widget(self._journey_row(event, card))
            self._box.addWidget(card)

    def _journey_filters(self, journey: JourneyOverview) -> Card:
        card = Card(
            "Your journey",
            f"{journey.shown} of {journey.total_events} entries",
            theme=self._theme,
            icon_name="route",
            parent=self._host,
        )
        chips = FlowRow(horizontal_spacing=7, vertical_spacing=7, parent=card)
        for kind, count in journey.counts:
            chip = FilterChip(
                KIND_LABELS.get(kind, kind.title()),
                value=kind,
                count=count,
                parent=card,
            )
            chip.setChecked(kind in self._kinds)
            chip.clicked.connect(lambda _checked=False, key=kind: self._toggle_kind(key))
            chips.add_widget(chip)
        if self._kinds or self._period != ALL_TIME:
            clear = QPushButton("Clear", card)
            clear.setObjectName("LinkButton")
            clear.clicked.connect(self._clear_kinds)
            chips.add_widget(clear)
        card.add_widget(chips)
        card.add_widget(
            caption(
                "Filtering changes what is listed, never what a figure says.",
                parent=card,
                wrap=True,
            )
        )
        return card

    def _journey_row(self, event: JourneyEvent, parent: QWidget) -> InfoRow:
        return InfoRow(
            event.title,
            meta=f"{event.when_label} - {event.detail}",
            trailing_badge=event.kind_label.rstrip("s"),
            theme=self._theme,
            icon_name=event.icon,
            parent=parent,
        )

    # -------------------------------------------------------------- records

    def _render_records(self) -> None:
        journey = self._journey
        if journey is None or not journey.has_records:
            self._box.addWidget(
                self._nothing_here(
                    "No records yet",
                    "A record here is a day that happened: your longest "
                    "session, your furthest distance, the heaviest set you "
                    "logged. Nothing is compared with anybody else.",
                )
            )
            return

        if journey.records:
            tiles = [
                self._record_tile(record) for record in journey.records
            ]
            self._box.addWidget(
                build_responsive_grid(
                    tiles, columns=3, min_item_width=240, gap=14, parent=self._host
                )
            )

        if journey.exercise_records:
            card = Card(
                "Movement by movement",
                "The heaviest set you logged for each",
                theme=self._theme,
                icon_name="training",
                parent=self._host,
            )
            for record in journey.exercise_records:
                card.add_widget(
                    InfoRow(
                        record.label,
                        meta=f"{record.detail} - {record.when_label}"
                        if record.when_label
                        else record.detail,
                        trailing=record.value,
                        theme=self._theme,
                        icon_name="training",
                        parent=card,
                    )
                )
            self._box.addWidget(card)

        note = Card(
            "What a record is here",
            "Your own history, and nobody else's",
            theme=self._theme,
            icon_name="info",
            parent=self._host,
        )
        note.add_widget(
            secondary(
                "Every record on this page is measured against your own "
                "earlier sessions. Pulse does not rank you against other "
                "people, and a record is reported as something that happened "
                "on a day - not as a bar you have to clear again.",
                parent=note,
                wrap=True,
            )
        )
        self._box.addWidget(note)

    def _record_tile(self, record: PersonalRecord) -> StatTile:
        detail = record.detail
        if record.when_label:
            detail = f"{detail} - {record.when_label}"
        return StatTile(
            record.label,
            record.value,
            hint=detail,
            theme=self._theme,
            icon_name="sparkle",
            parent=self._host,
        )

    # --------------------------------------------------------------- report

    def _render_report(self) -> None:
        report = self._report
        if report is None:
            return

        summary = Card(
            report.title,
            report.range_label,
            theme=self._theme,
            icon_name="clipboard-check",
            parent=self._host,
        )
        summary.add_widget(secondary(report.summary, parent=summary, wrap=True))
        if report.part_week_note:
            summary.add_widget(caption(report.part_week_note, parent=summary, wrap=True))
        summary.add_widget(
            caption(
                "Everything below is counted from your records. A section "
                "with nothing in it says so rather than being left out.",
                parent=summary,
                wrap=True,
            )
        )

        buttons = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=summary)
        csv_button = QPushButton("Export as CSV", summary)
        csv_button.setObjectName("GhostButton")
        csv_button.clicked.connect(self._export_csv)
        pdf_button = QPushButton("Export as PDF", summary)
        pdf_button.setObjectName("GhostButton")
        pdf_button.clicked.connect(self._export_pdf)
        buttons.add_widgets([csv_button, pdf_button])
        summary.add_widget(buttons)
        self._box.addWidget(summary)

        for section in report.sections:
            card = Card(
                section.title,
                theme=self._theme,
                icon_name="list",
                parent=self._host,
            )
            if section.is_empty:
                card.add_widget(secondary(section.empty_note, parent=card, wrap=True))
            else:
                for line in section.lines:
                    card.add_widget(
                        InfoRow(
                            line.label,
                            meta=line.detail or None,
                            trailing=line.value,
                            theme=self._theme,
                            icon_name="dot-grid",
                            parent=card,
                        )
                    )
            self._box.addWidget(card)

    # --------------------------------------------------------------- export

    def _export_csv(self) -> None:
        report = self._report
        if report is None:
            return
        path = self._ask_where(f"pulse-week-{report.start.isoformat()}.csv", "CSV (*.csv)")
        if path is None:
            return
        try:
            written = write_text(path, self._services.reports.to_csv(report))
        except PulseError as error:
            self._say_it_failed(str(error))
            return
        self._say_where(written)

    def _export_pdf(self) -> None:
        report = self._report
        if report is None:
            return
        path = self._ask_where(f"pulse-week-{report.start.isoformat()}.pdf", "PDF (*.pdf)")
        if path is None:
            return
        try:
            written = write_report_pdf(report, path)
        except PulseError as error:
            self._say_it_failed(str(error))
            return
        self._say_where(written)

    def _ask_where(self, suggested: str, filters: str) -> str | None:
        """Let the student choose where the file goes. Nothing is written
        anywhere they did not pick."""
        start = str(Path.home() / "Documents" / suggested)
        chosen, _filter = QFileDialog.getSaveFileName(
            self, "Save the report", start, filters
        )
        return chosen or None

    def _say_where(self, path: Path) -> None:
        QMessageBox.information(
            self,
            "Report saved",
            f"The report was written to:\n{path}",
        )

    def _say_it_failed(self, message: str) -> None:
        # The error is shown, not swallowed: a report the student thinks they
        # have and does not is worse than one that failed out loud.
        QMessageBox.warning(self, "The report was not written", message)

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
        chart.period_selected.connect(self._on_period_clicked)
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

    def _on_period_clicked(self, point: object) -> None:
        """A bar was clicked: open the first day of that period in the feed."""
        start = getattr(point, "start", None)
        if start is not None:
            self.day_selected.emit(start)
