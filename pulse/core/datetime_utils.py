"""Date and time helpers shared by the data layer, services and UI."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Final, Iterator

DAY_NAMES: Final[tuple[str, ...]] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
DAY_ABBREVIATIONS: Final[tuple[str, ...]] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

MONTH_NAMES: Final[tuple[str, ...]] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def today() -> date:
    return date.today()


def now() -> datetime:
    return datetime.now()


def iso_now() -> str:
    """Current local time as an ISO-8601 string (seconds precision)."""
    return datetime.now().replace(microsecond=0).isoformat()


def day_name(day_of_week: int) -> str:
    """Name of a weekday where Monday is 0, matching :meth:`date.weekday`."""
    return DAY_NAMES[day_of_week % 7]


def day_abbreviation(day_of_week: int) -> str:
    return DAY_ABBREVIATIONS[day_of_week % 7]


def format_full_date(value: date) -> str:
    """``Tuesday, 9 December 2026`` - locale-independent and unambiguous."""
    return f"{DAY_NAMES[value.weekday()]}, {value.day} {MONTH_NAMES[value.month - 1]} {value.year}"


def format_short_date(value: date) -> str:
    """``9 Dec`` for compact lists."""
    return f"{value.day} {MONTH_NAMES[value.month - 1][:3]}"


def format_relative_date(value: date, *, reference: date | None = None) -> str:
    """``Today`` / ``Yesterday`` / ``9 Dec`` depending on distance."""
    ref = reference or today()
    delta = (value - ref).days
    if delta == 0:
        return "Today"
    if delta == -1:
        return "Yesterday"
    if delta == 1:
        return "Tomorrow"
    return format_short_date(value)


def format_duration(minutes: int) -> str:
    """Render a minute count as ``45 min`` or ``1 h 20 min``."""
    minutes = max(0, int(minutes))
    hours, remainder = divmod(minutes, 60)
    if hours and remainder:
        return f"{hours} h {remainder} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def format_time(value: time) -> str:
    """24-hour ``HH:MM`` - stable across locales and easy to sort."""
    return f"{value.hour:02d}:{value.minute:02d}"


def parse_iso_date(value: str) -> date:
    return date.fromisoformat(value)


def parse_hhmm(value: str) -> time:
    """Parse ``H:MM`` or ``HH:MM`` into a :class:`datetime.time`."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected HH:MM, got {value!r}")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"{value!r} is not a valid time of day")
    return time(hour=hour, minute=minute)


def week_bounds(reference: date | None = None, *, week_start: int = 0) -> tuple[date, date]:
    """Return the inclusive ``(first_day, last_day)`` of ``reference``'s week.

    ``week_start`` uses the same numbering as :meth:`date.weekday` (Monday 0),
    so a Sunday-first week is ``week_start=6``.
    """
    ref = reference or today()
    offset = (ref.weekday() - week_start) % 7
    start = ref - timedelta(days=offset)
    return start, start + timedelta(days=6)


def trailing_window(days: int, *, reference: date | None = None) -> tuple[date, date]:
    """Inclusive window of the last ``days`` days, ending at ``reference``."""
    if days < 1:
        raise ValueError("days must be >= 1")
    end = reference or today()
    return end - timedelta(days=days - 1), end


def iter_dates(start: date, end: date) -> Iterator[date]:
    """Yield every date from ``start`` to ``end`` inclusive."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)
