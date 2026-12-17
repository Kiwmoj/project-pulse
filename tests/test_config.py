"""Application configuration and path resolution."""

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from pulse.config import paths
from pulse.config.app_config import AppConfig, load_config
from pulse.config.constants import APP_BUNDLE_ID, APP_NAME, APP_VERSION, ENV_DATA_DIR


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


def test_each_platform_stores_its_data_where_that_platform_expects(
    monkeypatch,
) -> None:
    """The database goes where the operating system puts application data.

    It matters beyond tidiness on macOS: inside the App Store sandbox the
    home directory is the application's own container, so asking for
    ``~/Library/Application Support`` lands inside the container without the
    application needing to know it is sandboxed.
    """
    monkeypatch.delenv(ENV_DATA_DIR, raising=False)
    home = Path.home()

    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    windows = paths.default_data_dir()
    assert windows.name == APP_NAME
    assert "AppData" in windows.parts

    monkeypatch.setattr(paths.sys, "platform", "darwin")
    mac = paths.default_data_dir()
    assert mac == (home / "Library" / "Application Support" / APP_NAME).resolve()

    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    linux = paths.default_data_dir()
    assert linux == (home / ".local" / "share" / APP_NAME.lower()).resolve()


def test_the_data_directory_can_always_be_moved(monkeypatch, tmp_path: Path) -> None:
    """One environment variable relocates everything, on every platform."""
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path / "elsewhere"))
    for platform in ("win32", "darwin", "linux"):
        monkeypatch.setattr(paths.sys, "platform", platform)
        assert paths.default_data_dir() == (tmp_path / "elsewhere").resolve()


def test_the_macos_bundle_is_described_consistently() -> None:
    """The bundle Apple is given says the same as the application it holds.

    The spec reads the identifier and the version from the constants rather
    than repeating them, and a mismatch between the two is the kind of thing
    App Store Connect rejects an upload for.
    """
    spec = (Path(__file__).resolve().parent.parent / "pulse-macos.spec").read_text(
        encoding="utf-8"
    )
    assert "APP_BUNDLE_ID" in spec
    assert 'bundle_identifier=APP_BUNDLE_ID' in spec
    assert '"CFBundleShortVersionString": APP_VERSION' in spec
    # Reverse-DNS, as Apple requires, and no capital letters or underscores.
    assert APP_BUNDLE_ID.count(".") >= 2
    assert APP_BUNDLE_ID == APP_BUNDLE_ID.lower()
    assert "_" not in APP_BUNDLE_ID


def test_the_sandbox_asks_for_nothing_it_does_not_need() -> None:
    """The entitlements say what PULSE can do, and nothing more.

    This test changed when accounts were added. It used to assert that no
    network entitlement existed at all, which was the mechanism behind "it
    never leaves this computer": macOS enforced it rather than us promising
    it. An application that can sync is an application that can talk, so that
    is gone and cannot be got back.

    What is still asserted is the shape of what remains: outgoing connections
    only, no camera or microphone, no address book or calendar. Nothing can
    connect *to* PULSE, because there is no network.server key.
    """
    root = Path(__file__).resolve().parent.parent / "packaging" / "macos"
    with (root / "Pulse.entitlements").open("rb") as handle:
        entitlements = plistlib.load(handle)

    assert entitlements["com.apple.security.app-sandbox"] is True
    assert entitlements["com.apple.security.files.user-selected.read-write"] is True
    # Outgoing, for the optional account server.
    assert entitlements["com.apple.security.network.client"] is True
    # Nothing may dial in.
    assert "com.apple.security.network.server" not in entitlements
    assert not any(
        key.startswith("com.apple.security.device") for key in entitlements
    )
    assert not any(
        key.startswith("com.apple.security.personal-information")
        for key in entitlements
    )

    with (root / "Pulse.inherit.entitlements").open("rb") as handle:
        inherited = plistlib.load(handle)
    assert inherited["com.apple.security.inherit"] is True
