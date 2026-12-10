"""Application configuration and path resolution."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from pulse.config import paths
from pulse.config.app_config import AppConfig, load_config
from pulse.config.constants import APP_VERSION, ENV_DATA_DIR


def test_defaults_are_sane() -> None:
    config = AppConfig()
    assert config.version == APP_VERSION
    assert config.log_level == "INFO"
    assert config.database_path.name == "pulse.db"
    assert config.log_path.parent == config.log_dir


def test_config_is_immutable(config: AppConfig) -> None:
    with pytest.raises(ValidationError):
        config.log_level = "DEBUG"  # type: ignore[misc]


def test_load_config_prefers_explicit_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path / "from-env"))
    config = load_config(data_dir=tmp_path / "explicit")
    assert config.data_dir == tmp_path / "explicit"


def test_load_config_falls_back_to_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path / "from-env"))
    assert load_config().data_dir == (tmp_path / "from-env").resolve()


def test_unknown_log_level_falls_back_to_info() -> None:
    assert load_config(log_level="chatty").log_level == "INFO"


def test_ensure_dirs_creates_the_tree(tmp_path: Path) -> None:
    config = AppConfig(data_dir=tmp_path / "fresh")
    root = config.ensure_dirs()
    assert root.is_dir()
    assert config.log_dir.is_dir()


def test_bundled_assets_exist() -> None:
    assert paths.ICONS_DIR.is_dir()
    assert paths.icon_file("command-center").is_file()
    assert (paths.ASSETS_DIR / "icons" / "logo.svg").is_file()


def test_every_navigation_icon_is_bundled() -> None:
    from pulse.ui.navigation import NAV_PAGES

    missing = [page.icon for page in NAV_PAGES if not paths.icon_file(page.icon).is_file()]
    assert missing == []
