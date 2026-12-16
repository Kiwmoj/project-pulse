"""Design tokens: the vocabulary every Pulse component is built from.

These dataclasses are plain data and import no Qt, which keeps the design
system inspectable and testable on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class ColorTokens:
    """Semantic colour roles. Components reference roles, never raw hex."""

    # surfaces, from furthest back to closest to the user
    background: str
    surface: str
    surface_alt: str
    surface_raised: str
    surface_hover: str

    # lines
    border: str
    border_strong: str
    divider: str

    # text
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str

    # primary accent
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_border: str
    #: The accent as *writing*. A fill bright enough to carry black text is
    #: never legible as text itself, so the ink has its own role and the two
    #: cannot be confused: ``accent`` fills, ``accent_ink`` is read.
    accent_ink: str

    # secondary accent - restrained violet, used sparingly
    secondary: str
    secondary_soft: str

    # status
    success: str
    warning: str
    danger: str

    # category hues: the fixed set activity types and schedule categories are
    # colour-coded from. They are deliberately a closed palette - a category
    # picks a hue from here rather than carrying a colour of its own.
    hue_blue: str
    hue_violet: str
    hue_green: str
    hue_amber: str
    hue_rose: str
    hue_teal: str
    hue_slate: str

    # data display
    chart_grid: str
    chart_track: str
    overlay: str

    # chrome
    scrollbar: str
    scrollbar_hover: str
    shadow: str


@dataclass(frozen=True, slots=True)
class Typography:
    """Type scale in pixels, plus the weights the design system uses."""

    display: int = 30
    title: int = 21
    heading: int = 16
    subheading: int = 14
    body: int = 13
    label: int = 12
    caption: int = 11
    micro: int = 10
    metric: int = 26

    weight_regular: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    weight_bold: int = 700

    def scaled(self, factor: float) -> "Typography":
        """Return the same scale resized by ``factor`` (used by density)."""

        def px(value: int) -> int:
            return max(9, round(value * factor))

        return Typography(
            display=px(self.display),
            title=px(self.title),
            heading=px(self.heading),
            subheading=px(self.subheading),
            body=px(self.body),
            label=px(self.label),
            caption=px(self.caption),
            micro=px(self.micro),
            metric=px(self.metric),
        )


@dataclass(frozen=True, slots=True)
class Metrics:
    """Spacing, sizing and radii for one density setting."""

    key: str
    label: str
    type_scale: Typography

    page_margin: int
    section_gap: int
    grid_gap: int
    card_padding: int
    card_gap: int

    radius_lg: int
    radius_md: int
    radius_sm: int

    sidebar_width: int
    header_height: int
    nav_item_height: int
    control_height: int
    icon_size: int
    icon_tile: int

    @staticmethod
    def for_density(density: str) -> "Metrics":
        return _DENSITIES.get(density, _DENSITIES["comfortable"])


_COMFORTABLE: Final[Metrics] = Metrics(
    key="comfortable",
    label="Comfortable",
    type_scale=Typography(),
    page_margin=30,
    section_gap=24,
    grid_gap=18,
    card_padding=20,
    card_gap=14,
    radius_lg=18,
    radius_md=13,
    radius_sm=9,
    sidebar_width=238,
    header_height=56,
    nav_item_height=42,
    control_height=34,
    icon_size=18,
    icon_tile=36,
)

_COMPACT: Final[Metrics] = Metrics(
    key="compact",
    label="Compact",
    type_scale=Typography().scaled(0.92),
    page_margin=20,
    section_gap=16,
    grid_gap=12,
    card_padding=15,
    card_gap=10,
    radius_lg=15,
    radius_md=11,
    radius_sm=8,
    sidebar_width=210,
    header_height=48,
    nav_item_height=36,
    control_height=30,
    icon_size=16,
    icon_tile=31,
)

_DENSITIES: Final[dict[str, Metrics]] = {
    _COMFORTABLE.key: _COMFORTABLE,
    _COMPACT.key: _COMPACT,
}

DENSITY_CHOICES: Final[tuple[tuple[str, str], ...]] = tuple(
    (metrics.label, metrics.key) for metrics in _DENSITIES.values()
)


@dataclass(frozen=True, slots=True)
class Theme:
    """A named colour scheme."""

    key: str
    name: str
    description: str
    is_dark: bool
    colors: ColorTokens
