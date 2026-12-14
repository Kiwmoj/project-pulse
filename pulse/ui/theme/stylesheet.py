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

from PySide6.QtGui import QColor

from pulse.config.paths import icon_file
from pulse.core.errors import ConfigurationError
from pulse.ui.theme.qss import SHEETS, combined
from pulse.ui.theme.tokens import Metrics, Theme

__all__ = ["SHEETS", "build_stylesheet", "chip_rules", "style_values"]

#: How strongly a category chip is tinted with its own hue.
TINT_ALPHA = 38
BORDER_ALPHA = 90
#: The colour roles a category chip can carry, as the catalogue uses them.
CHIP_ROLES = (
    "accent",
    "success",
    "warning",
    "danger",
    "violet",
    "hue_blue",
    "hue_violet",
    "hue_green",
    "hue_amber",
    "hue_rose",
    "hue_teal",
    "hue_slate",
)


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


def chip_rules(theme: Theme, metrics: Metrics) -> str:
    """One rule per category colour, rendered into the application sheet.

    A chip used to carry its own stylesheet, worked out from its hue when it
    was built. Setting a stylesheet on a widget makes Qt rebuild the style
    for that widget and its children, and a feed draws one chip per row, so
    a long list paid for it over and over. The colours are finite and known
    here, so the rules are written once per theme and a chip only says which
    role it is.
    """
    from pulse.ui.theme.theme_manager import ThemeManager  # circular at import time

    lines = []
    for role in CHIP_ROLES:
        hue = QColor(ThemeManager.role_color(theme, role))
        fill = QColor(hue)
        fill.setAlpha(TINT_ALPHA)
        line = QColor(hue)
        line.setAlpha(BORDER_ALPHA)
        lines.append(
            f'#CategoryChip[role="{role}"] {{ background-color: rgba('
            f"{fill.red()},{fill.green()},{fill.blue()},{fill.alphaF():.3f}); "
            f"border: 1px solid rgba({line.red()},{line.green()},{line.blue()},"
            f"{line.alphaF():.3f}); border-radius: {metrics.radius_sm}px; }}"
        )
        lines.append(
            f'#CategoryChip[role="{role}"] #ChipText {{ color: {hue.name()}; '
            f"font-size: {metrics.type_scale.micro}px; font-weight: 600; }}"
        )
    return "\n".join(lines)


def build_stylesheet(theme: Theme, metrics: Metrics) -> str:
    """Render the whole stylesheet for a theme/density combination.

    A placeholder with no value is a mistake in a fragment, not something to
    paper over, so it is reported rather than left in the output for Qt to
    silently ignore.
    """
    values = style_values(theme, metrics)
    try:
        return Template(combined()).substitute(values) + "\n" + chip_rules(theme, metrics)
    except KeyError as exc:
        raise ConfigurationError(
            "The interface stylesheet refers to a design token that does not exist.",
            detail=f"unknown placeholder {exc} for theme {theme.key}",
        ) from exc
