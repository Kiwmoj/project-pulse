"""Choosing the numbers written up the side of a chart.

Labelling the tallest bar and half of it gives a reader "387" and "194":
true, and unreadable. People read a chart against round numbers, so the
scale is built from the steps anyone would choose by hand - 1, 2, 2.5, 5
and their multiples of ten - and the axis runs to the next round number
above the data rather than stopping wherever the data happened to reach.
"""

from __future__ import annotations

from math import ceil, floor, log10

#: Steps a person would choose, within each power of ten.
_STEPS: tuple[float, ...] = (1.0, 2.0, 2.5, 5.0, 10.0)


def nice_step(span: float, divisions: int = 4, *, whole: bool = False) -> float:
    """A round interval that splits ``span`` into roughly ``divisions`` parts."""
    if span <= 0 or divisions <= 0:
        return 1.0
    rough = span / divisions
    power = 10.0 ** floor(log10(rough))
    step = 10.0 * power
    for candidate in _STEPS:
        if rough <= candidate * power:
            step = candidate * power
            break
    if whole:
        # Minutes and sessions come in ones; half a session is not a scale.
        step = max(1.0, float(round(step)))
    return step


def nice_axis(
    peak: float,
    *,
    bottom: float = 0.0,
    divisions: int = 4,
    unit: str = "",
    whole: bool = False,
) -> tuple[list[tuple[float, str]], float, float]:
    """Round labels for an axis, with the range they should be drawn in.

    Returns the ticks, the bottom of the range and the top of it. The top is
    always a labelled line above the tallest value, so a bar never runs off
    the end of the chart and the chart never ends on an unlabelled edge.
    """
    if peak <= bottom:
        return [(bottom, _format(bottom, unit))], bottom, bottom + 1.0

    step = nice_step(peak - bottom, divisions, whole=whole)
    start = floor(bottom / step) * step
    top = ceil(peak / step) * step
    if top <= peak:  # the tallest value would touch the frame
        top += step

    ticks: list[tuple[float, str]] = []
    value = start
    while value <= top + step / 1000:
        ticks.append((value, _format(value, unit)))
        value += step
    return ticks, start, top


def _format(value: float, unit: str) -> str:
    text = f"{value:g}"
    return f"{text} {unit}" if unit else text


__all__ = ["nice_axis", "nice_step"]
