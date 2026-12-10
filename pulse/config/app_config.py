"""Runtime application configuration.

``AppConfig`` is resolved once during start-up from defaults, environment
variables and command-line arguments. It is immutable: user-editable
preferences live in the database (see
:class:`pulse.services.settings_service.SettingsService`), not here.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pulse.config import constants, paths

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class AppConfig(BaseModel):
    """Immutable start-up configuration for a single application process."""

    model_config = ConfigDict(frozen=True)

    app_name: str = constants.APP_NAME
    display_name: str = constants.APP_DISPLAY_NAME
    version: str = constants.APP_VERSION
    data_dir: Path = Field(default_factory=paths.default_data_dir)
    log_level: LogLevel = "INFO"
    log_to_console: bool = True

    @field_validator("data_dir", mode="before")
    @classmethod
    def _expand_data_dir(cls, value: object) -> object:
        if isinstance(value, (str, Path)):
            return Path(value).expanduser()
        return value

    @property
    def database_path(self) -> Path:
        return paths.database_path(self.data_dir)

    @property
    def log_path(self) -> Path:
        return paths.log_path(self.data_dir)

    @property
    def log_dir(self) -> Path:
        return paths.log_dir(self.data_dir)

    def ensure_dirs(self) -> Path:
        """Create every directory the application writes to."""
        return paths.ensure_data_dirs(self.data_dir)


def load_config(
    *,
    data_dir: Path | str | None = None,
    log_level: str | None = None,
    log_to_console: bool = True,
) -> AppConfig:
    """Build an :class:`AppConfig` from explicit arguments and the environment.

    Precedence: explicit argument > environment variable > default.
    """
    resolved_level = (log_level or os.environ.get(constants.ENV_LOG_LEVEL) or "INFO").upper()
    if resolved_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        resolved_level = "INFO"

    kwargs: dict[str, object] = {
        "log_level": resolved_level,
        "log_to_console": log_to_console,
    }
    if data_dir is not None:
        kwargs["data_dir"] = Path(data_dir)
    return AppConfig(**kwargs)
