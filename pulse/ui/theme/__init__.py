"""The PULSE design system.

A theme is a set of colour tokens; a density is a set of metrics. The
stylesheet is generated from the two, so a component never hard-codes a colour
or a radius and restyling the whole application is a one-line change.
"""

from pulse.ui.theme.palette import DEFAULT_THEME_KEY, THEMES, theme_choices, theme_for_key
from pulse.ui.theme.stylesheet import build_stylesheet
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.theme.tokens import ColorTokens, Metrics, Theme, Typography

__all__ = [
    "ColorTokens",
    "Metrics",
    "Theme",
    "Typography",
    "THEMES",
    "DEFAULT_THEME_KEY",
    "theme_for_key",
    "theme_choices",
    "build_stylesheet",
    "ThemeManager",
]
