"""The services behind the redesigned pages.

These run without Qt: the feed, the calendar layout and the recommendation
engine are plain Python over the repositories, and that is what makes them
testable at all.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from pulse.data.context import DataContext
from pulse.data.models import Activity, SchoolScheduleEntry
from pulse.services.activity_service import ActivityService, FeedFilter
from pulse.services.recommendation_service import RecommendationService
from pulse.services.schedule_service import ScheduleService, layout_day
from pulse.services.search_service import SearchService


@pytest.fixture
def activity_service(seeded: DataContext) -> ActivityService:
    return ActivityService(seeded)


@pytest.fixture
def schedule_service(seeded: DataContext) -> ScheduleService:
    return ScheduleService(seeded)


@pytest.fixture
def blank(memory_db) -> DataContext:
    """A second, empty database, for the "nothing recorded" cases."""
    return DataContext(memory_db)


# ------------------------------------------------------------ activity feed


def test_feed_returns_everything_newest_first(activity_service: ActivityService) -> None:
    feed = activity_service.feed(FeedFilter())
    titles = [item.title for group in feed.groups for item in group.activities]
    # Two activities share today; the newer record of the two comes first.
    assert titles == ["Mobility", "Morning run", "Walk", "Football"]
    assert feed.summary.count == 4
    assert feed.summary.total_minutes == 125


def test_feed_filters_by_type(activity_service: ActivityService) -> None:
    feed = activity_service.feed(FeedFilter().with_type_toggled("run"))
    titles = [item.title for group in feed.groups for item in group.activities]
    assert titles == ["Morning run"]
    assert feed.summary.count == 1


def test_feed_search_matches_title_and_notes(seeded: DataContext) -> None:
    seeded.activities.add(
        Activity(
            title="Cycle to school",
            activity_type="cycle",
            occurred_on=date(2026, 3, 10),
            duration_minutes=20,
            notes="Along the canal path",
        )
    )
    service = ActivityService(seeded)
    assert [a.title for g in service.feed(FeedFilter().with_search("canal")).groups
            for a in g.activities] == ["Cycle to school"]


def test_feed_distinguishes_no_records_from_no_matches(
    tmp_path, activity_service: ActivityService
) -> None:
    from pulse.data.database import Database
    from pulse.data.migrations import migrate

    fresh = Database(tmp_path / "blank.db")
    fresh.connect()
    migrate(fresh)
    empty = ActivityService(DataContext(fresh)).feed(FeedFilter())
    assert not empty.has_records and empty.is_empty

    fresh.close()

    narrowed = activity_service.feed(FeedFilter().with_search("zzzz"))
    assert narrowed.has_records, "the history is not empty"
    assert narrowed.is_empty, "but nothing matches"
    assert narrowed.total_stored == 4


def test_duration_sorts_render_one_flat_list(activity_service: ActivityService) -> None:
    feed = activity_service.feed(FeedFilter().with_sort("longest"))
    assert len(feed.groups) == 1, "day headings would be misleading here"
    assert [a.duration_minutes for a in feed.groups[0].activities] == [60, 30, 20, 15]


def test_update_and_delete_round_trip(activity_service: ActivityService) -> None:
    stored = activity_service.recent(limit=1)[0]
    changed = stored.model_copy(update={"duration_minutes": 99})
    activity_service.update(changed)
    assert activity_service.get(stored.id).duration_minutes == 99

    assert activity_service.delete(stored.id) is True
    assert activity_service.get(stored.id) is None


def test_distance_only_counts_where_it_applies() -> None:
    with pytest.raises(ValueError):
        Activity(
            title="Lifting",
            activity_type="strength",
            occurred_on=date(2026, 3, 11),
            duration_minutes=40,
            distance_km=5.0,
        )


# --------------------------------------------------------------- the week


def test_week_groups_entries_by_day(
    schedule_service: ScheduleService, today: date
) -> None:
    week = schedule_service.week(today)
    assert week.entry_count == 2
    assert week.day_for(today.weekday()).count == 2
    assert week.start.weekday() == 0 and (week.end - week.start).days == 6


def test_overlapping_entries_get_side_by_side_columns() -> None:
    entries = [
        SchoolScheduleEntry(title="Maths", day_of_week=0, start_time="09:00", end_time="10:00"),
        SchoolScheduleEntry(title="Lab", day_of_week=0, start_time="09:30", end_time="10:30"),
        SchoolScheduleEntry(title="Chem", day_of_week=0, start_time="09:45", end_time="10:15"),
        SchoolScheduleEntry(title="Lunch", day_of_week=0, start_time="12:00", end_time="12:30"),
    ]
    placed = {item.entry.title: (item.column, item.column_count) for item in layout_day(entries)}
    assert placed["Maths"] == (0, 3)
    assert placed["Lab"] == (1, 3)
    assert placed["Chem"] == (2, 3)
    assert placed["Lunch"] == (0, 1), "a clear slot keeps the full width"


def test_free_gaps_name_what_they_sit_between(
    schedule_service: ScheduleService, today: date
) -> None:
    gaps = schedule_service.free_gaps(today.weekday())
    assert len(gaps) == 1
    gap = gaps[0]
    assert gap.start == time(9, 20) and gap.end == time(14, 0)
    assert "Biology" in gap.describe() and "Mathematics" in gap.describe()


def test_clash_detection_ignores_the_entry_itself(
    schedule_service: ScheduleService, seeded: DataContext, today: date
) -> None:
    stored = seeded.schedule.by_day()[today.weekday()][0]
    assert schedule_service.clashes_with(stored) == []

    overlapping = SchoolScheduleEntry(
        title="Clinic", day_of_week=today.weekday(), start_time="09:00", end_time="09:40"
    )
    assert [c.title for c in schedule_service.clashes_with(overlapping)] == ["Biology"]


# ------------------------------------------------------- the actual engine


def test_recommendations_come_from_the_timetable_and_history(
    seeded: DataContext, today: date
) -> None:
    service = RecommendationService(seeded, ScheduleService(seeded))
    suggestions = service.suggestions(reference=today, now=time(9, 30), limit=3)

    assert suggestions, "a free period and a history should produce something"
    gap = next(s for s in suggestions if s.rule == "free_gap")
    # The gap opens at 09:20 when Biology ends, but half of it has already
    # gone by 09:30, so the suggestion starts from now rather than the past.
    assert gap.start == time(9, 30) and gap.end == time(14, 0)
    assert "Biology" in gap.reason, "the reason must name the real records"
    assert gap.minutes > 0
    assert len({s.activity_type for s in suggestions}) == len(suggestions)


def test_an_empty_database_suggests_nothing(tmp_path, today: date) -> None:
    from pulse.data.database import Database
    from pulse.data.migrations import migrate

    fresh = Database(tmp_path / "blank.db")
    fresh.connect()
    migrate(fresh)
    service = RecommendationService(DataContext(fresh), ScheduleService(DataContext(fresh)))
    assert service.suggestions(reference=today, now=time(9, 0)) == ()
    fresh.close()


def test_every_suggestion_can_explain_itself(seeded: DataContext, today: date) -> None:
    service = RecommendationService(seeded, ScheduleService(seeded))
    for suggestion in service.suggestions(reference=today, now=time(8, 0)):
        assert suggestion.reason.strip(), suggestion.rule
        assert suggestion.title.strip()


# ----------------------------------------------------------------- search


def test_search_finds_activities_and_timetable(seeded: DataContext) -> None:
    results = SearchService(seeded).search("bio")
    assert [r.kind for r in results] == ["Schedule"]
    assert results[0].title == "Biology"

    assert [r.title for r in SearchService(seeded).search("run")] == ["Morning run"]


def test_search_ignores_blank_and_single_characters(seeded: DataContext) -> None:
    service = SearchService(seeded)
    assert service.search("") == ()
    assert service.search("   ") == ()


def test_search_never_invents_a_module_it_cannot_read(seeded: DataContext) -> None:
    kinds = {result.kind for result in SearchService(seeded).search("a")}
    assert kinds <= {"Activity", "Schedule"}


def test_the_catalog_and_the_model_agree_on_what_can_be_measured() -> None:
    """Two places name these types; a test keeps them from drifting apart."""
    from pulse.data.models import DISTANCE_TYPES, INCLINE_TYPES
    from pulse.services.catalog import ACTIVITY_TYPES

    assert {info.key for info in ACTIVITY_TYPES if info.supports_distance} == DISTANCE_TYPES
    assert {info.key for info in ACTIVITY_TYPES if info.supports_incline} == INCLINE_TYPES
