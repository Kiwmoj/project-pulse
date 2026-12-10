"""The application's navigation model.

One declarative list drives the sidebar, the page stack, the header titles and
the "start page" setting, so adding a module in a later phase means adding a
:class:`PageSpec` and a page class - nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final


@dataclass(frozen=True, slots=True)
class PageSpec:
    """Everything the shell needs to know about one page."""

    key: str
    label: str
    title: str
    subtitle: str
    icon: str
    #: What the module will do. Shown on the page's empty state while the
    #: module is not implemented yet.
    summary: str = ""
    planned: tuple[str, ...] = field(default_factory=tuple)
    #: Development phase that delivers the module. ``None`` means "shipped".
    phase: str | None = None

    @property
    def is_implemented(self) -> bool:
        return self.phase is None


COMMAND_CENTER: Final[PageSpec] = PageSpec(
    key="command_center",
    label="Command Center",
    title="Command Center",
    subtitle="Your day at a glance",
    icon="command-center",
)

NAV_PAGES: Final[tuple[PageSpec, ...]] = (
    COMMAND_CENTER,
    PageSpec(
        key="schedule",
        label="My Schedule",
        title="My Schedule",
        subtitle="Lessons, study blocks and commitments",
        icon="schedule",
        summary=(
            "My Schedule will hold your weekly timetable and show where movement "
            "and recovery actually fit between lessons."
        ),
        planned=(
            "Weekly timetable editor with subjects, rooms and times",
            "Free-window detection between commitments",
            "Study-break and recovery suggestions placed around classes",
        ),
        phase="Phase 2",
    ),
    PageSpec(
        key="activity",
        label="Activity",
        title="Activity",
        subtitle="What you did, and when",
        icon="activity",
        summary=(
            "Activity will be where you log movement - walks, runs, sport, "
            "mobility work and study breaks - and review it over time."
        ),
        planned=(
            "Quick logging for everyday movement",
            "Duration, intensity and type for every entry",
            "Daily and weekly history with filters",
        ),
        phase="Phase 2",
    ),
    PageSpec(
        key="training",
        label="Training",
        title="Training",
        subtitle="Plans built around your week",
        icon="training",
        summary=(
            "Training will hold your workout plans, each one built from "
            "exercises with sets, reps and progression."
        ),
        planned=(
            "Workout builder with an exercise library",
            "Sets, reps, load and rest per exercise",
            "Session runner with a timer, and progression over weeks",
        ),
        phase="Phase 3",
    ),
    PageSpec(
        key="achievements",
        label="Achievements",
        title="Achievements",
        subtitle="Milestones worth keeping",
        icon="achievements",
        summary=(
            "Achievements will recognise real milestones - consistency, "
            "personal bests and recovery habits - based only on what you record."
        ),
        planned=(
            "Milestone catalogue across movement, consistency and recovery",
            "Automatic unlocking from your own records",
            "Streak and personal-best tracking",
        ),
        phase="Phase 3",
    ),
    PageSpec(
        key="analytics",
        label="Analytics",
        title="Analytics",
        subtitle="Patterns across weeks and months",
        icon="analytics",
        summary=(
            "Analytics will chart your movement, sleep-adjacent recovery and "
            "study load so you can see patterns rather than single days."
        ),
        planned=(
            "Interactive trend charts over weeks and months",
            "Load, recovery and consistency breakdowns",
            "Correlation between study blocks and activity",
        ),
        phase="Phase 4",
    ),
    PageSpec(
        key="journal",
        label="Journal",
        title="Journal",
        subtitle="How the work felt",
        icon="journal",
        summary=(
            "Journal will be a short daily reflection: how training felt, how "
            "school went, and what to change tomorrow."
        ),
        planned=(
            "Daily entries with an optional mood rating",
            "Prompts tied to the day's activity",
            "Search and review across the term",
        ),
        phase="Phase 4",
    ),
    PageSpec(
        key="settings",
        label="Settings",
        title="Settings",
        subtitle="Appearance, preferences and storage",
        icon="settings",
    ),
)

#: Pages shown in the main navigation list (Settings sits in the footer).
PRIMARY_PAGES: Final[tuple[PageSpec, ...]] = tuple(
    page for page in NAV_PAGES if page.key != "settings"
)
SETTINGS_PAGE: Final[PageSpec] = NAV_PAGES[-1]
DEFAULT_PAGE_KEY: Final[str] = COMMAND_CENTER.key

_BY_KEY: Final[dict[str, PageSpec]] = {page.key: page for page in NAV_PAGES}


def page_for_key(key: str | None) -> PageSpec:
    """Resolve a page key, falling back to the Command Center."""
    if key and key in _BY_KEY:
        return _BY_KEY[key]
    return COMMAND_CENTER


def page_keys() -> tuple[str, ...]:
    return tuple(_BY_KEY)
