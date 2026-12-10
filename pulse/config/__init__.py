"""Application configuration: constants, filesystem paths and runtime config."""

from pulse.config.app_config import AppConfig, load_config
from pulse.config.constants import (
    APP_DISPLAY_NAME,
    APP_NAME,
    APP_ORGANISATION,
    APP_VERSION,
    DEFAULT_WINDOW_SIZE,
    MIN_WINDOW_SIZE,
)

__all__ = [
    "AppConfig",
    "load_config",
    "APP_NAME",
    "APP_DISPLAY_NAME",
    "APP_ORGANISATION",
    "APP_VERSION",
    "MIN_WINDOW_SIZE",
    "DEFAULT_WINDOW_SIZE",
]
