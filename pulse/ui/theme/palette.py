"""The PULSE palette.

One look, and these are its rules.

The canvas is a warm off-white and every card is plain white, so the page
reads as paper rather than as a screen. Type is near-black. One colour does
the pointing - a lime that appears as a fill, never as writing - and it is
spent sparingly: the button you are meant to press, the bar for this week,
the row you are on. Everything else is black, white and the grey between
them, which is what lets the lime mean something when it turns up.

Two accent roles rather than one, because they are not interchangeable:
``accent`` is the fill, bright enough that black text sits on it; and
``accent_ink`` is the accent as writing, dark enough to read on white. A
link painted in the fill colour would be invisible, which is how neon
palettes usually go wrong.

The category hues - the closed set that activity types and schedule
categories are coloured from - are deepened for a light background: a hue
that glows on black is a smear on white.
"""

from __future__ import annotations

from typing import Final

from pulse.ui.theme.tokens import ColorTokens, Theme

CITRUS: Final[Theme] = Theme(
    key="citrus",
    name="Citrus",
    description="Paper-white surfaces, near-black type, and one lime that does the pointing.",
    is_dark=False,
    colors=ColorTokens(
        background="#F1F3EC",
        surface="#FFFFFF",
        surface_alt="#F7F9F1",
        surface_raised="#FFFFFF",
        surface_hover="#ECEFE2",
        border="#E3E7D9",
        border_strong="#C9D0B8",
        divider="#EAEDE2",
        text_primary="#13170F",
        text_secondary="#565C4E",
        text_muted="#848A77",
        text_on_accent="#141A08",
        accent="#C8F24B",
        accent_hover="#D5F96D",
        accent_pressed="#B2DD36",
        accent_soft="#EDFBCA",
        accent_border="#D3EB97",
        accent_ink="#41590F",
        secondary="#2C3A1C",
        secondary_soft="#E7EBDC",
        success="#2F7D32",
        warning="#A9700F",
        danger="#C03A2B",
        hue_blue="#2F62C4",
        hue_violet="#6A4CC4",
        hue_green="#2F7D32",
        hue_amber="#A9700F",
        hue_rose="#BE3F5C",
        hue_teal="#0E7A72",
        hue_slate="#5B6353",
        chart_grid="#E5E9DB",
        chart_track="#EDF0E3",
        overlay="#191D12",
        scrollbar="#D3D9C5",
        scrollbar_hover="#BBC3A8",
        shadow="#C6CDB6",
    ),
)

#: Every theme Pulse ships. There is one: the look is the product's, not a
#: preference, and a second palette is a file away if that ever changes.
THEMES: Final[dict[str, Theme]] = {CITRUS.key: CITRUS}

DEFAULT_THEME_KEY: Final[str] = CITRUS.key


def theme_for_key(key: str | None) -> Theme:
    """Resolve a stored theme key, falling back to the default if unknown.

    A database written by an older build carries ``graphite`` or ``obsidian``
    here. That is not an error to report at a student - the look simply
    changed - so an unknown key quietly becomes the one theme there is.
    """
    if key and key in THEMES:
        return THEMES[key]
    return THEMES[DEFAULT_THEME_KEY]


def theme_choices() -> tuple[tuple[str, str], ...]:
    """``(display name, key)`` pairs, for anything that offers a choice."""
    return tuple((theme.name, theme.key) for theme in THEMES.values())
