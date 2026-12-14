"""Filesystem locations used by the application.

All writable application data lives under a single root directory so the
application can be made portable, backed up, or redirected during tests by
setting the ``PULSE_DATA_DIR`` environment variable.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pulse.config.constants import (
    APP_NAME,
    DATABASE_FILENAME,
    ENV_DATA_DIR,
    LOG_FILENAME,
)

def _package_root() -> Path:
    """Where the read-only resources that ship with Pulse are.

    Running from the source tree that is the ``pulse`` package itself. In a
    PyInstaller build the Python files are inside the executable and the
    assets are unpacked beside it, under the folder PyInstaller reports in
    ``sys._MEIPASS``; ``__file__`` points into the archive there and cannot
    be used to find them.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle) / "pulse"
    return Path(__file__).resolve().parent.parent


#: Directory of the installed ``pulse`` package (read-only resources).
PACKAGE_ROOT: Path = _package_root()
ASSETS_DIR: Path = PACKAGE_ROOT / "assets"
ICONS_DIR: Path = ASSETS_DIR / "icons"


def default_data_dir() -> Path:
    """Return the platform-appropriate writable data directory."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser().resolve()

    # One dimension decides this - which operating system is running - so it
    # is read from one place, which also means a test can ask what the other
    # platforms would do without pretending to be them.
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return (root / APP_NAME).resolve()

    if sys.platform == "darwin":
        # Where macOS expects an application's own files to live. Inside the
        # App Store sandbox the home directory is already the application's
        # container, so the same path lands in the right place there without
        # the application having to know it is sandboxed.
        return (Path.home() / "Library" / "Application Support" / APP_NAME).resolve()

    xdg = os.environ.get("XDG_DATA_HOME")
    root = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return (root / APP_NAME.lower()).resolve()


def database_path(data_dir: Path | None = None) -> Path:
    return (data_dir or default_data_dir()) / DATABASE_FILENAME


def log_dir(data_dir: Path | None = None) -> Path:
    return (data_dir or default_data_dir()) / "logs"


def log_path(data_dir: Path | None = None) -> Path:
    return log_dir(data_dir) / LOG_FILENAME


def ensure_data_dirs(data_dir: Path | None = None) -> Path:
    """Create the data directory tree if needed and return its root."""
    root = data_dir or default_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    log_dir(root).mkdir(parents=True, exist_ok=True)
    return root


def icon_file(name: str) -> Path:
    """Return the path of a bundled SVG icon (``name`` without extension)."""
    return ICONS_DIR / f"{name}.svg"
