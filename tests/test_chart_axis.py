"""The numbers written up the side of a chart.

A chart that labels the tallest bar and half of it tells the reader "387"
and "194". Both are true; neither is readable. These are the rules that
make the scale something a person recognises at a glance.
"""

from __future__ import annotations

import pytest

from pulse.ui.widgets.charts.axis import nice_axis, nice_step

#: What a person would accept as a round number on an axis.
ROUND_ENOUGH = (1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)


def _is_round(step: float) -> bool:
    while step < 1:
        step *= 10
    while step >= 1000:
        step /= 10
    return any(abs(step - value) < 1e-9 for value in ROUND_ENOUGH)


@pytest.mark.parametrize("peak", [1, 7, 42, 95, 194, 387, 1234, 5000])
def test_the_steps_are_numbers_people_count_in(peak: int) -> None:
    ticks, _bottom, _top = nice_axis(peak, whole=True)
    assert len(ticks) >= 2
    step = ticks[1][0] - ticks[0][0]
    assert _is_round(step), f"{step} is not a step anyone would choose"


@pytest.mark.parametrize("peak", [1, 7, 42, 95, 194, 387, 1234, 5000])
def test_the_tallest_bar_always_fits_under_the_top_line(peak: int) -> None:
    """The top of the chart is a labelled line above the data, never through it."""
    ticks, bottom, top = nice_axis(peak, whole=True)
    assert top > peak
    assert bottom == 0
    assert ticks[-1][0] == pytest.approx(top)


def test_minutes_are_never_labelled_in_fractions() -> None:
    """Half a minute is not a scale a student reads a week in."""
    ticks, _bottom, _top = nice_axis(2, whole=True)
    for value, label in ticks:
        assert value == int(value)
        assert "." not in label


def test_an_empty_chart_still_has_a_scale() -> None:
    ticks, bottom, top = nice_axis(0)
    assert ticks == [(0.0, "0")]
    assert (bottom, top) == (0.0, 1.0)


def test_a_weight_axis_starts_near_the_lightest_lift_not_at_zero() -> None:
    """A progression from 60 kg to 92.5 kg is unreadable drawn from zero."""
    ticks, bottom, top = nice_axis(92.5, bottom=60.0, unit="kg")
    assert bottom <= 60.0
    assert top > 92.5
    assert all(label.endswith(" kg") for _value, label in ticks)


def test_the_step_shrinks_as_the_range_does() -> None:
    assert nice_step(1000) > nice_step(100) > nice_step(10)
