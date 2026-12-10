"""Date and time helpers."""

from __future__ import annotations

from datetime import date, time

import pytest

from pulse.core import datetime_utils as dt


def test_day_names_wrap() -> None:
    assert dt.day_name(0) == "Monday"
    assert dt.day_name(6) == "Sunday"
    assert dt.day_name(7) == "Monday"
    assert dt.day_abbreviation(2) == "Wed"


def test_formatting_is_unambiguous() -> None:
    day = date(2026, 12, 9)
    assert dt.format_full_date(day) == "Wednesday, 9 December 2026"
    assert dt.format_short_date(day) == "9 Dec"
    assert dt.format_time(time(8, 5)) == "08:05"


def test_relative_dates() -> None:
    day = date(2026, 12, 9)
    assert dt.format_relative_date(day, reference=day) == "Today"
    assert dt.format_relative_date(date(2026, 12, 8), reference=day) == "Yesterday"
    assert dt.format_relative_date(date(2026, 12, 10), reference=day) == "Tomorrow"
    assert dt.format_relative_date(date(2026, 12, 1), reference=day) == "1 Dec"


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, "0 min"), (45, "45 min"), (60, "1 h"), (80, "1 h 20 min"), (-5, "0 min")],
)
def test_duration_formatting(minutes: int, expected: str) -> None:
    assert dt.format_duration(minutes) == expected


def test_parse_hhmm() -> None:
    assert dt.parse_hhmm(" 9:05 ") == time(9, 5)
    for bad in ("25:00", "08:70", "0900", "", "a:b"):
        with pytest.raises(ValueError):
            dt.parse_hhmm(bad)


def test_week_bounds_for_both_week_starts() -> None:
    wednesday = date(2026, 12, 9)
    monday_start, monday_end = dt.week_bounds(wednesday, week_start=0)
    assert (monday_start.weekday(), monday_end.weekday()) == (0, 6)
    assert monday_start == date(2026, 12, 7)

    sunday_start, sunday_end = dt.week_bounds(wednesday, week_start=6)
    assert sunday_start == date(2026, 12, 6)
    assert (sunday_end - sunday_start).days == 6


def test_trailing_window_is_inclusive() -> None:
    end = date(2026, 12, 9)
    start, stop = dt.trailing_window(7, reference=end)
    assert stop == end
    assert (stop - start).days == 6
    with pytest.raises(ValueError):
        dt.trailing_window(0)


def test_iter_dates_is_inclusive() -> None:
    days = list(dt.iter_dates(date(2026, 12, 7), date(2026, 12, 9)))
    assert days == [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)]


def test_iso_now_is_parseable() -> None:
    from datetime import datetime

    assert datetime.fromisoformat(dt.iso_now())
