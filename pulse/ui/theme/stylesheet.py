"""Renders the application stylesheet for a theme and density.

The stylesheet itself lives in :mod:`pulse.ui.theme.qss`, one module per group
of components. This module does one job: take those fragments, substitute the
active theme's colours and the active density's measurements into them, and
hand the result to Qt.

Qt Style Sheets use braces, so the fragments are :class:`string.Template`
sources (``$colour``, ``${radius_md}px``) rather than f-strings.
"""

from __future__ import annotations

from dataclasses import asdict
from string import Template

from pulse.config.paths import icon_file
from pulse.core.errors import ConfigurationError
from pulse.ui.theme.qss import SHEETS, combined
from pulse.ui.theme.tokens import Metrics, Theme

__all__ = ["SHEETS", "build_stylesheet", "style_values"]


def style_values(theme: Theme, metrics: Metrics) -> dict[str, object]:
    """Every placeholder a fragment may use, resolved for this combination."""
    values: dict[str, object] = {}
    values.update(asdict(theme.colors))
    for key, value in asdict(metrics).items():
        if isinstance(value, (int, str)):
            values[key] = value
    for key, value in asdict(metrics.type_scale).items():
        values[f"fs_{key}"] = value

    # Qt reads an icon in a stylesheet from a path, and wants forward slashes
    # on every platform, so the few icons the sheet draws itself are resolved
    # here rather than written into a fragment as a literal path.
    values["icon_chevron_down"] = icon_file("chevron-down-muted").as_posix()
    return values


def build_stylesheet(theme: Theme, metrics: Metrics) -> str:
    """Render the whole stylesheet for a theme/density combination.

    A placeholder with no value is a mistake in a fragment, not something to
    paper over, so it is reported rather than left in the output for Qt to
    silently ignore.
    """
    values = style_values(theme, metrics)
    try:
        return Template(combined()).substitute(values)
    except KeyError as exc:
        raise ConfigurationError(
            "The interface stylesheet refers to a design token that does not exist.",
            detail=f"unknown placeholder {exc} for theme {theme.key}",
        ) from exc
