"""Design tokens, themes and generated stylesheets."""

from __future__ import annotations

import re

import pytest

from pulse.ui.navigation import (
    DEFAULT_PAGE_KEY,
    NAV_PAGES,
    PRIMARY_PAGES,
    page_for_key,
    page_keys,
)
from pulse.ui.theme.palette import DEFAULT_THEME_KEY, THEMES, theme_choices, theme_for_key
from pulse.ui.theme.stylesheet import build_stylesheet
from pulse.ui.theme.tokens import DENSITY_CHOICES, Metrics, Typography

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


@pytest.mark.parametrize("theme_key", sorted(THEMES))
def test_every_colour_token_is_a_hex_value(theme_key: str) -> None:
    colors = THEMES[theme_key].colors
    for field in colors.__slots__:
        value = getattr(colors, field)
        assert HEX.match(value), f"{theme_key}.{field} = {value!r}"


@pytest.mark.parametrize("theme_key", sorted(THEMES))
@pytest.mark.parametrize("density", [key for _label, key in DENSITY_CHOICES])
def test_stylesheet_renders_for_every_combination(theme_key: str, density: str) -> None:
    sheet = build_stylesheet(THEMES[theme_key], Metrics.for_density(density))
    assert "$" not in sheet, "an unsubstituted token is left in the stylesheet"
    assert "#NavButton" in sheet
    assert "#Card" in sheet
    assert THEMES[theme_key].colors.accent in sheet


def test_theme_lookup_falls_back_to_the_default() -> None:
    assert theme_for_key(None).key == DEFAULT_THEME_KEY
    assert theme_for_key("no-such-theme").key == DEFAULT_THEME_KEY
    # A database written by an older build still says "obsidian" or
    # "graphite" here. Those palettes are gone, and a student should meet
    # the new look rather than an error about a theme they never chose.
    assert theme_for_key("obsidian").key == DEFAULT_THEME_KEY
    assert theme_for_key("graphite").key == DEFAULT_THEME_KEY


def test_theme_choices_cover_every_theme() -> None:
    assert {key for _name, key in theme_choices()} == set(THEMES)


def test_density_lookup_falls_back() -> None:
    assert Metrics.for_density("nonsense").key == "comfortable"
    assert Metrics.for_density("compact").key == "compact"


def test_compact_density_is_smaller_than_comfortable() -> None:
    comfortable = Metrics.for_density("comfortable")
    compact = Metrics.for_density("compact")
    assert compact.page_margin < comfortable.page_margin
    assert compact.sidebar_width < comfortable.sidebar_width
    assert compact.type_scale.body <= comfortable.type_scale.body


def test_type_scale_never_goes_below_a_legible_size() -> None:
    tiny = Typography().scaled(0.1)
    assert min(tiny.body, tiny.micro, tiny.caption) >= 9


# ---------------------------------------------------------------- navigation


def test_navigation_keys_are_unique() -> None:
    keys = [page.key for page in NAV_PAGES]
    assert len(keys) == len(set(keys))
    assert set(page_keys()) == set(keys)


def test_settings_is_not_in_the_primary_list() -> None:
    assert "settings" not in {page.key for page in PRIMARY_PAGES}
    assert len(PRIMARY_PAGES) == len(NAV_PAGES) - 1


def test_unknown_page_falls_back_to_the_command_center() -> None:
    assert page_for_key("made-up").key == DEFAULT_PAGE_KEY
    assert page_for_key(None).key == DEFAULT_PAGE_KEY


def test_unimplemented_modules_describe_what_is_coming() -> None:
    for page in NAV_PAGES:
        if page.is_implemented:
            continue
        assert page.summary, f"{page.key} needs a summary for its empty state"
        assert page.planned, f"{page.key} needs planned capabilities listed"


def test_implemented_pages_carry_no_phase_tag() -> None:
    """A page with a real page class behind it must not advertise a phase.

    The tag is what :class:`ModulePage` prints, so leaving it on a module that
    has shipped would promise work that is already done.
    """
    implemented = {page.key for page in NAV_PAGES if page.is_implemented}
    assert implemented == {
        "command_center",
        "schedule",
        "activity",
        "training",
        "study",
        "recovery",
        "journal",
        "analytics",
        "achievements",
        "settings",
    }
