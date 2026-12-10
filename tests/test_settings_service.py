"""Preference defaults, validation and persistence across restarts."""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse.data.context import DataContext
from pulse.data.database import Database
from pulse.data.migrations import migrate
from pulse.services.settings_service import DEFAULTS, SettingKeys, SettingsService


def test_defaults_when_nothing_is_stored(settings: SettingsService) -> None:
    assert settings.theme_key() == DEFAULTS[SettingKeys.THEME]
    assert settings.density() == "comfortable"
    assert settings.start_page() == "command_center"
    assert settings.week_start() == 0
    assert settings.confirm_exit() is False
    assert settings.display_name() == ""
    assert settings.window_state() == {}


def test_values_round_trip(settings: SettingsService) -> None:
    settings.set_theme_key("obsidian")
    settings.set_density("compact")
    settings.set_start_page("settings")
    settings.set_week_start(6)
    settings.set_confirm_exit(True)

    assert settings.theme_key() == "obsidian"
    assert settings.density() == "compact"
    assert settings.start_page() == "settings"
    assert settings.week_start() == 6
    assert settings.confirm_exit() is True


def test_invalid_density_is_rejected(settings: SettingsService) -> None:
    with pytest.raises(ValueError):
        settings.set_density("enormous")


def test_invalid_week_start_is_rejected(settings: SettingsService) -> None:
    with pytest.raises(ValueError):
        settings.set_week_start(3)


def test_corrupted_stored_values_fall_back(settings: SettingsService) -> None:
    settings._repo.set(SettingKeys.DENSITY, "ludicrous")  # noqa: SLF001 - deliberate
    settings._repo.set(SettingKeys.WEEK_START, 42)  # noqa: SLF001 - deliberate
    assert settings.density() == "comfortable"
    assert settings.week_start() == 0


def test_display_name_is_validated(settings: SettingsService) -> None:
    with pytest.raises(ValueError):
        settings.set_display_name("   ")
    settings.set_display_name("  Alex  ")
    assert settings.display_name() == "Alex"


def test_window_state_round_trip(settings: SettingsService) -> None:
    state = {"x": 100, "y": 60, "width": 1400, "height": 900, "maximised": False}
    settings.set_window_state(state)
    assert settings.window_state() == state


def test_all_preferences_includes_defaults(settings: SettingsService) -> None:
    settings.set_theme_key("daylight")
    values = settings.all_preferences()
    assert values[SettingKeys.THEME] == "daylight"
    assert set(values) == set(DEFAULTS)


def test_reset_restores_defaults_without_touching_records(settings: SettingsService) -> None:
    settings.set_theme_key("obsidian")
    settings.set_display_name("Alex")
    settings.reset_to_defaults()

    assert settings.theme_key() == DEFAULTS[SettingKeys.THEME]
    assert settings.display_name() == "Alex", "recorded data must survive a preference reset"


def test_settings_survive_a_restart(data_dir: Path) -> None:
    """Close the database, reopen it, and expect the same preferences back."""
    path = data_dir / "pulse.db"

    first = DataContext.open(path)
    SettingsService(first).set_theme_key("daylight")
    SettingsService(first).set_density("compact")
    SettingsService(first).set_display_name("Alex Carter")
    SettingsService(first).set_window_state({"width": 1200, "height": 800})
    first.close()

    second = DataContext.open(path)
    restored = SettingsService(second)
    try:
        assert restored.theme_key() == "daylight"
        assert restored.density() == "compact"
        assert restored.display_name() == "Alex Carter"
        assert restored.window_state()["width"] == 1200
    finally:
        second.close()


def test_a_second_connection_sees_committed_writes(data_dir: Path) -> None:
    path = data_dir / "shared.db"
    writer = Database(path)
    writer.connect()
    migrate(writer)
    SettingsService(DataContext(writer)).set_theme_key("obsidian")

    reader = Database(path)
    reader.connect()
    try:
        assert SettingsService(DataContext(reader)).theme_key() == "obsidian"
    finally:
        reader.close()
        writer.close()
