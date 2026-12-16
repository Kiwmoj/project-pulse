"""Immutable application constants.

Nothing in this module may import Qt: it is used by headless tests and by the
data layer.
"""

from __future__ import annotations

from typing import Final

APP_NAME: Final[str] = "Pulse"
APP_DISPLAY_NAME: Final[str] = "PULSE"
APP_TAGLINE: Final[str] = "Movement, focus and progress."
APP_ORGANISATION: Final[str] = "Pulse Labs"
#: Reverse-DNS identifier for the macOS application bundle. Apple requires
#: one that belongs to the developer account the application is submitted
#: from, so this is replaced with the identifier registered there.
APP_BUNDLE_ID: Final[str] = "com.pulselabs.pulse"
APP_VERSION: Final[str] = "1.0.0"
APP_PHASE: Final[str] = "Phase 1 - Foundation"

DATABASE_FILENAME: Final[str] = "pulse.db"
LOG_FILENAME: Final[str] = "pulse.log"
LOG_MAX_BYTES: Final[int] = 1_048_576
LOG_BACKUP_COUNT: Final[int] = 3

#: Environment variable that relocates all writable application data.
#: Used by the test-suite and by portable installations.
ENV_DATA_DIR: Final[str] = "PULSE_DATA_DIR"
ENV_LOG_LEVEL: Final[str] = "PULSE_LOG_LEVEL"

#: The smallest the window goes, and it is a measured figure rather than a
#: wish: at 860 every page lays out without cutting anything off, and below
#: it the dashboard, the recovery check-in and the rule book start to. The
#: layout sweep runs at exactly this width, so the number cannot quietly
#: stop being true. Between here and ``WIDE_LAYOUT_WIDTH`` the sidebar
#: shows icons only.
MIN_WINDOW_SIZE: Final[tuple[int, int]] = (860, 560)
#: At or above this width the sidebar carries its labels and the header
#: shows the date beside the search box.
WIDE_LAYOUT_WIDTH: Final[int] = 960
DEFAULT_WINDOW_SIZE: Final[tuple[int, int]] = (1360, 860)

#: Width of the invisible frame used for edge-resizing the frameless window.
RESIZE_MARGIN: Final[int] = 6
