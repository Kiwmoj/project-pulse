"""Reusable interface components.

Every component here is styled through the design system's object names rather
than inline colours, so the whole application restyles from one place.
"""

from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.calendar import WeekCalendar, WeekHeader
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.charts import WeeklyActivityChart
from pulse.ui.widgets.chip import CategoryChip, ColorDot, FilterChip
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.exercise_row import ExerciseRow
from pulse.ui.widgets.flow_row import FlowLayout, FlowRow
from pulse.ui.widgets.frameless import ResizeFrame
from pulse.ui.widgets.header_bar import HeaderBar
from pulse.ui.widgets.icon_button import IconButton
from pulse.ui.widgets.icon_tile import IconTile
from pulse.ui.widgets.labels import (
    body,
    caption,
    display,
    heading,
    metric_label,
    metric_value,
    mono,
    muted,
    secondary,
    section_label,
    subheading,
    title,
)
from pulse.ui.widgets.layout_helpers import clear_layout, divider, hbox, spacer, vbox
from pulse.ui.widgets.list_row import InfoRow
from pulse.ui.widgets.nav_button import NavButton
from pulse.ui.widgets.plan_card import PlanCard
from pulse.ui.widgets.progress_meter import ProgressMeter
from pulse.ui.widgets.profile_button import ProfileButton
from pulse.ui.widgets.scroll_page import ScrollPage
from pulse.ui.widgets.search_field import SearchField
from pulse.ui.widgets.section import PageHeader, SectionHeader
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.widgets.sidebar import Sidebar
from pulse.ui.widgets.stat_tile import StatTile
from pulse.ui.widgets.suggestion_card import SuggestionCard
from pulse.ui.widgets.timeline import DayTimeline

__all__ = [
    "ActivityRow",
    "Card",
    "CategoryChip",
    "ColorDot",
    "DayTimeline",
    "FilterChip",
    "IconButton",
    "ProfileButton",
    "SearchField",
    "SegmentedControl",
    "SuggestionCard",
    "WeekCalendar",
    "WeekHeader",
    "EmptyState",
    "ExerciseRow",
    "FlowLayout",
    "FlowRow",
    "HeaderBar",
    "IconTile",
    "InfoRow",
    "NavButton",
    "PageHeader",
    "PlanCard",
    "ProgressMeter",
    "ScrollPage",
    "ResizeFrame",
    "SectionHeader",
    "Sidebar",
    "StatTile",
    "WeeklyActivityChart",
    "body",
    "caption",
    "clear_layout",
    "display",
    "divider",
    "hbox",
    "heading",
    "metric_label",
    "metric_value",
    "mono",
    "muted",
    "secondary",
    "section_label",
    "spacer",
    "subheading",
    "title",
    "vbox",
]
