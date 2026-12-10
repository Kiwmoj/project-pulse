"""Search across the records the application actually holds.

The header's search box is wired to this. It looks in recorded activities, in
the weekly timetable and in the training plans, because those are the places
that hold text a student would search for; it does not pretend to search
modules that store nothing yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from pulse.core.datetime_utils import day_name, format_duration, format_relative_date
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.catalog import activity_type, schedule_category, workout_focus

logger = get_logger(__name__)

#: Below this, a search matches too much to be useful.
MIN_QUERY_LENGTH: Final[int] = 2
MAX_RESULTS: Final[int] = 8


@dataclass(frozen=True, slots=True)
class SearchResult:
    """One hit, with everything needed to show and open it."""

    kind: str
    title: str
    subtitle: str
    icon: str
    color_role: str
    page_key: str
    record_id: int | None


class SearchService:
    """Finds stored records whose text contains a query."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    def search(self, query: str, *, limit: int = MAX_RESULTS) -> tuple[SearchResult, ...]:
        """Matching activities, timetable entries and plans, in that order."""
        needle = query.strip().lower()
        if len(needle) < MIN_QUERY_LENGTH:
            return ()

        results: list[SearchResult] = []
        results.extend(self._activities(needle))
        results.extend(self._schedule(needle))
        results.extend(self._plans(needle))
        logger.debug("Search %r matched %s records", query, len(results))
        return tuple(results[:limit])

    # ---------------------------------------------------------------- sources

    def _activities(self, needle: str) -> list[SearchResult]:
        found: list[SearchResult] = []
        for item in self._data.activities.list_filtered(sort="newest"):
            info = activity_type(item.activity_type)
            haystack = f"{item.title} {item.notes or ''} {info.label}".lower()
            if needle not in haystack:
                continue
            detail = f"{info.label} - {format_duration(item.duration_minutes)}"
            if item.distance_km:
                detail += f" - {item.distance_km:g} km"
            found.append(
                SearchResult(
                    kind="Activity",
                    title=item.title,
                    subtitle=f"{format_relative_date(item.occurred_on)} - {detail}",
                    icon=info.icon,
                    color_role=info.color_role,
                    page_key="activity",
                    record_id=item.id,
                )
            )
        return found

    def _schedule(self, needle: str) -> list[SearchResult]:
        found: list[SearchResult] = []
        for entry in self._data.schedule.list_all():
            info = schedule_category(entry.category)
            haystack = (
                f"{entry.title} {entry.subject or ''} {entry.location or ''} {info.label}"
            ).lower()
            if needle not in haystack:
                continue
            place = f" - {entry.location}" if entry.location else ""
            found.append(
                SearchResult(
                    kind="Schedule",
                    title=entry.title,
                    subtitle=f"{day_name(entry.day_of_week)} {entry.time_range}{place}",
                    icon=info.icon,
                    color_role=info.color_role,
                    page_key="schedule",
                    record_id=entry.id,
                )
            )
        return found

    def _plans(self, needle: str) -> list[SearchResult]:
        """Training plans, matched on their name, description and exercises."""
        found: list[SearchResult] = []
        exercises = self._data.workout_exercises.by_workout()
        for workout in self._data.workouts.list_all():
            if workout.id is None:  # pragma: no cover - stored rows have ids
                continue
            info = workout_focus(workout.focus)
            steps = exercises.get(workout.id, [])
            haystack = " ".join(
                [workout.name, workout.notes or "", info.label]
                + [step.name for step in steps]
            ).lower()
            if needle not in haystack:
                continue
            detail = f"{info.label} plan - {format_duration(workout.planned_minutes)}"
            if steps:
                detail += f" - {len(steps)} {'exercise' if len(steps) == 1 else 'exercises'}"
            found.append(
                SearchResult(
                    kind="Training",
                    title=workout.name,
                    subtitle=detail,
                    icon=info.icon,
                    color_role=info.color_role,
                    page_key="training",
                    record_id=workout.id,
                )
            )
        return found
