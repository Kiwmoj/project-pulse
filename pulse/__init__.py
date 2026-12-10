"""PULSE - a fitness, movement and productivity desktop application for students.

This package contains the complete application foundation:

* :mod:`pulse.config`   - paths, constants and application configuration
* :mod:`pulse.core`     - logging, error types and shared utilities
* :mod:`pulse.data`     - SQLite connection management, migrations, models, repositories
* :mod:`pulse.services` - read/write services that sit between the UI and the data layer
* :mod:`pulse.ui`       - PySide6 widgets, pages, design system and main window
"""

from pulse.config.constants import APP_VERSION

__all__ = ["APP_VERSION"]
__version__ = APP_VERSION
