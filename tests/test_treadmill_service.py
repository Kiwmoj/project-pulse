"""The treadmill service: totals, personal bests and trends over time.

Every figure here has to come out of a record. These tests mostly check the
cases where there is nothing to divide, because that is where a service is
tempted to invent a zero.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pulse.data.context import DataContext
from pulse.data.models import Activity
from pulse.services.treadmill_service import (
    TREADMILL_TYPE,
    TreadmillService,
)


def _session(
    day: date,
    *,
    minutes: int = 30,
    distance: float | None = None,
    incline: float | None = None,
    title: str = "Treadmill",
) -> Activity:
    return Activity(
        title=title,
        activity_type=TREADMILL_TYPE,
        occurred_on=day,
        duration_minutes=minutes,
        distance_km=distance,
        incline_percent=incline,
    )


@pytest.fixture
def service(context: DataContext) -> TreadmillService:
    return TreadmillService(context)


# ------------------------------------------------------------------ nothing


def test_an_empty_library_reports_nothing_rather_than_zeroes(
    service: TreadmillService, today: date
) -> None:
    overview = service.overview(reference=today)
    assert not overview.has_records
    assert overview.summary.sessions == 0
    assert overview.summary.last_used is None
    assert overview.summary.average_speed_kmh is None
    assert overview.records == ()
    assert overview.recent == ()
    assert overview.weekly.is_empty
    assert overview.monthly.is_empty


def test_only_treadmill_sessions_are_counted(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=30, distance=5.0))
    context.activities.add(
        Activity(
            title="Morning run",
            activity_type="run",
            occurred_on=today,
            duration_minutes=40,
            distance_km=8.0,
        )
    )
    summary = service.summary()
    assert summary.sessions == 1
    assert summary.total_minutes == 30


# ------------------------------------------------------------------ totals


def test_totals_add_up_what_was_recorded(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=30, distance=5.0))
    context.activities.add(_session(today - timedelta(days=2), minutes=30, distance=7.0))

    summary = service.summary()
    assert summary.sessions == 2
    assert summary.total_minutes == 60
    assert summary.total_distance_km == 12.0
    assert summary.last_used == today
    assert summary.average_session_minutes == 30
    # 12 km in one hour, not the mean of 10 and 14.
    assert summary.average_speed_kmh == pytest.approx(12.0)


def test_average_speed_is_absent_when_no_distance_was_measured(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=30))
    assert service.summary().average_speed_kmh is None


# ----------------------------------------------------------------- records


def test_records_name_the_session_that_set_them(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    best = context.activities.add(
        _session(today - timedelta(days=1), minutes=55, distance=9.0, incline=6.0)
    )
    context.activities.add(_session(today, minutes=20, distance=2.0, incline=1.0))

    by_key = {record.key: record for record in service.records()}
    assert by_key["duration"].activity_id == best.id
    assert by_key["duration"].value == "55 min"
    assert by_key["distance"].value == "9 km"
    assert by_key["incline"].value == "6%"
    assert by_key["duration"].occurred_on == today - timedelta(days=1)


def test_a_record_nothing_measured_is_not_offered(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    """No distance recorded means no furthest run, not a nought-kilometre one."""
    context.activities.add(_session(today, minutes=30))

    keys = {record.key for record in service.records()}
    assert keys == {"duration"}


def test_the_fastest_average_comes_from_speed_not_distance(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=60, distance=10.0))  # 10 km/h
    quick = context.activities.add(
        _session(today - timedelta(days=1), minutes=20, distance=4.0)  # 12 km/h
    )
    by_key = {record.key: record for record in service.records()}
    assert by_key["speed"].activity_id == quick.id
    assert by_key["distance"].value == "10 km"


# ------------------------------------------------------------------ trends


def test_the_weekly_trend_covers_the_range_asked_for(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=30, distance=5.0))

    series = service.series("week", reference=today, periods=4)
    assert series.grain == "week"
    assert len(series.points) == 4
    assert series.points[-1].sessions == 1
    assert all(point.is_empty for point in series.points[:-1])
    assert series.active_periods == 1
    assert series.total_minutes == 30


def test_a_period_with_nothing_in_it_stays_empty(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    """An empty week is empty, not zero-filled to make a line look continuous."""
    series = service.series("week", reference=today, periods=3)
    assert series.is_empty
    assert [point.sessions for point in series.points] == [0, 0, 0]
    assert series.points[0].tooltip.endswith("nothing recorded")


def test_the_monthly_trend_walks_back_over_a_year_boundary(
    service: TreadmillService, context: DataContext
) -> None:
    january = date(2026, 1, 15)
    context.activities.add(_session(date(2025, 12, 4), minutes=25))
    context.activities.add(_session(january, minutes=35))

    series = service.series("month", reference=january, periods=3)
    assert [point.label for point in series.points] == ["Nov", "Dec", "Jan"]
    assert [point.minutes for point in series.points] == [0, 25, 35]
    assert series.points[1].start == date(2025, 12, 1)
    assert series.points[1].end == date(2025, 12, 31)


def test_a_session_outside_the_range_is_left_out_of_the_trend(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today - timedelta(weeks=20), minutes=45))
    series = service.series("week", reference=today, periods=4)
    assert series.is_empty
    # It is still counted in the totals, which cover everything recorded.
    assert service.summary().sessions == 1


def test_the_trend_tooltip_says_what_the_period_held(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    context.activities.add(_session(today, minutes=30, distance=5.0))
    series = service.series("week", reference=today, periods=1)
    tooltip = series.points[-1].tooltip
    assert "1 session" in tooltip
    assert "30 min" in tooltip
    assert "5 km" in tooltip


# ---------------------------------------------------------------- overview


def test_the_overview_reads_everything_in_one_pass(
    service: TreadmillService, context: DataContext, today: date
) -> None:
    for offset in range(3):
        context.activities.add(
            _session(today - timedelta(days=offset), minutes=30, distance=5.0)
        )

    overview = service.overview(reference=today, weeks=4, months=2, recent=2)
    assert overview.has_records
    assert overview.summary.sessions == 3
    assert len(overview.recent) == 2  # the history list is capped
    assert overview.recent[0].occurred_on == today  # newest first
    assert len(overview.weekly.points) == 4
    assert len(overview.monthly.points) == 2
