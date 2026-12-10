"""The shipped PULSE themes.

Graphite is the signature look: a deep graphite canvas, dark charcoal surfaces,
an electric blue primary accent and a restrained violet used only for secondary
emphasis. Obsidian is the same identity pushed darker for low-light rooms;
Daylight is the light counterpart for bright classrooms.
"""

from __future__ import annotations

from typing import Final

from pulse.ui.theme.tokens import ColorTokens, Theme

GRAPHITE: Final[Theme] = Theme(
    key="graphite",
    name="Graphite",
    description="Deep graphite canvas with electric blue accents. The signature Pulse look.",
    is_dark=True,
    colors=ColorTokens(
        background="#0E1116",
        surface="#161A21",
        surface_alt="#1B2029",
        surface_raised="#222834",
        surface_hover="#252C38",
        border="#242A34",
        border_strong="#333B49",
        divider="#1F242D",
        text_primary="#E9EDF4",
        text_secondary="#9CA7B8",
        text_muted="#6C7889",
        text_on_accent="#07101D",
        accent="#2F8BFF",
        accent_hover="#4E9EFF",
        accent_pressed="#1C73E0",
        accent_soft="#16243A",
        accent_border="#2A4A6B",
        secondary="#8C6CF0",
        secondary_soft="#221F3A",
        success="#3DD68C",
        warning="#F2B33D",
        danger="#F4685E",
        hue_blue="#3D9AFF",
        hue_violet="#9B7BF2",
        hue_green="#3DD68C",
        hue_amber="#F2B33D",
        hue_rose="#FF7A8A",
        hue_teal="#2FD4C4",
        hue_slate="#7F8CA3",
        chart_grid="#202733",
        chart_track="#1A1F28",
        overlay="#05070A",
        scrollbar="#2A313D",
        scrollbar_hover="#3A4454",
        shadow="#05070A",
    ),
)

OBSIDIAN: Final[Theme] = Theme(
    key="obsidian",
    name="Obsidian",
    description="Near-black surfaces and higher contrast, for working at night.",
    is_dark=True,
    colors=ColorTokens(
        background="#06080B",
        surface="#0E1116",
        surface_alt="#13171E",
        surface_raised="#191E27",
        surface_hover="#1D2430",
        border="#1C222B",
        border_strong="#2B3441",
        divider="#171C24",
        text_primary="#F1F5FA",
        text_secondary="#96A2B4",
        text_muted="#64707F",
        text_on_accent="#050D18",
        accent="#3D95FF",
        accent_hover="#5FA8FF",
        accent_pressed="#2579E6",
        accent_soft="#111F33",
        accent_border="#28415F",
        secondary="#9578F5",
        secondary_soft="#1C1A30",
        success="#35CE84",
        warning="#EDAE34",
        danger="#F26055",
        hue_blue="#4AA2FF",
        hue_violet="#A287F7",
        hue_green="#35CE84",
        hue_amber="#EDAE34",
        hue_rose="#FF7183",
        hue_teal="#29CDBD",
        hue_slate="#78859B",
        chart_grid="#1A202A",
        chart_track="#141921",
        overlay="#000000",
        scrollbar="#232A35",
        scrollbar_hover="#333D4B",
        shadow="#000000",
    ),
)

DAYLIGHT: Final[Theme] = Theme(
    key="daylight",
    name="Daylight",
    description="Light surfaces with the same blue identity, for bright rooms.",
    is_dark=False,
    colors=ColorTokens(
        background="#F3F5F9",
        surface="#FFFFFF",
        surface_alt="#F6F8FC",
        surface_raised="#FFFFFF",
        surface_hover="#EDF1F8",
        border="#DEE4EE",
        border_strong="#C3CCDB",
        divider="#E6EBF3",
        text_primary="#121722",
        text_secondary="#4E5869",
        text_muted="#7A8697",
        text_on_accent="#FFFFFF",
        accent="#1668E0",
        accent_hover="#2B7BF2",
        accent_pressed="#0F54BC",
        accent_soft="#E6EFFD",
        accent_border="#B9D2F8",
        secondary="#6D4FD6",
        secondary_soft="#EEEAFC",
        success="#12855A",
        warning="#A8711A",
        danger="#C33C30",
        hue_blue="#1668E0",
        hue_violet="#6D4FD6",
        hue_green="#12855A",
        hue_amber="#A8711A",
        hue_rose="#C8415A",
        hue_teal="#0F7F7A",
        hue_slate="#5C6779",
        chart_grid="#E3E9F2",
        chart_track="#EDF1F7",
        overlay="#2A3344",
        scrollbar="#CBD4E1",
        scrollbar_hover="#AEB9CA",
        shadow="#AEB7C6",
    ),
)

THEMES: Final[dict[str, Theme]] = {
    GRAPHITE.key: GRAPHITE,
    OBSIDIAN.key: OBSIDIAN,
    DAYLIGHT.key: DAYLIGHT,
}

DEFAULT_THEME_KEY: Final[str] = GRAPHITE.key


def theme_for_key(key: str | None) -> Theme:
    """Resolve a stored theme key, falling back to the default if unknown."""
    if key and key in THEMES:
        return THEMES[key]
    return THEMES[DEFAULT_THEME_KEY]


def theme_choices() -> tuple[tuple[str, str], ...]:
    """``(display name, key)`` pairs for the Settings page selector."""
    return tuple((theme.name, theme.key) for theme in THEMES.values())
