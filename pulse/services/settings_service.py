"""User preferences, persisted locally.

Every preference the UI exposes has a key, a default and a typed accessor here.
Unknown or corrupted stored values fall back to the default rather than
breaking start-up.
"""

from __future__ import annotations

import json
from typing import Any, Final

from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext

logger = get_logger(__name__)


class SettingKeys:
    """Canonical preference keys. Namespaced so the table stays readable."""

    THEME: Final[str] = "appearance.theme"
    DENSITY: Final[str] = "appearance.density"
    START_PAGE: Final[str] = "general.start_page"
    WEEK_START: Final[str] = "general.week_start"
    CONFIRM_EXIT: Final[str] = "general.confirm_exit"
    WINDOW_STATE: Final[str] = "window.state"
    #: Which version of the shipped library this database has been offered.
    LIBRARY: Final[str] = "library.version"
    #: Which version of the usage-reporting notice the student has been shown.
    #: Reporting stays off until this matches the current notice, so there is
    #: no window where PULSE collects because a dialog has not appeared yet.
    REPORTING_NOTICE: Final[str] = "reporting.notice_version"
    REPORTING_ENABLED: Final[str] = "reporting.enabled"
    #: A random id for this installation. Not a person, and replaceable.
    REPORTING_INSTALL_ID: Final[str] = "reporting.install_id"
    #: Whether the student has been offered an account at start-up and made a
    #: choice. Once they have, PULSE stops asking: an application that offers
    #: the same thing every launch is one that has not listened.
    ACCOUNT_OFFERED: Final[str] = "account.offered"
    #: The earliest server revision this version of PULSE could not read, or 0.
    #: Syncing starts from just before it while it is set, so updating PULSE
    #: brings those records in without the student having to do anything. Kept
    #: in the per-computer settings on purpose: whether a record can be read is
    #: a fact about the version installed here, not about the account.
    SYNC_UNREADABLE_FROM: Final[str] = "sync.unreadable_from"


DEFAULTS: Final[dict[str, Any]] = {
    SettingKeys.THEME: "citrus",
    SettingKeys.DENSITY: "comfortable",
    SettingKeys.START_PAGE: "command_center",
    SettingKeys.WEEK_START: 0,
    SettingKeys.CONFIRM_EXIT: False,
}

DENSITIES: Final[tuple[str, ...]] = ("comfortable", "compact")
WEEK_START_CHOICES: Final[tuple[tuple[str, int], ...]] = (("Monday", 0), ("Sunday", 6))


class SettingsService:
    """Typed, validated access to persisted preferences."""

    def __init__(self, data: DataContext) -> None:
        self._data = data
        self._repo = data.settings

    # ------------------------------------------------------------ appearance

    def theme_key(self) -> str:
        return self._repo.get_str(SettingKeys.THEME, DEFAULTS[SettingKeys.THEME])

    def set_theme_key(self, key: str) -> None:
        self._repo.set(SettingKeys.THEME, key)

    def density(self) -> str:
        value = self._repo.get_str(SettingKeys.DENSITY, DEFAULTS[SettingKeys.DENSITY])
        return value if value in DENSITIES else DEFAULTS[SettingKeys.DENSITY]

    def set_density(self, density: str) -> None:
        if density not in DENSITIES:
            raise ValueError(f"Unknown density: {density!r}")
        self._repo.set(SettingKeys.DENSITY, density)

    # --------------------------------------------------------------- general

    def start_page(self) -> str:
        return self._repo.get_str(SettingKeys.START_PAGE, DEFAULTS[SettingKeys.START_PAGE])

    def set_start_page(self, page_key: str) -> None:
        self._repo.set(SettingKeys.START_PAGE, page_key)

    def week_start(self) -> int:
        value = self._repo.get_int(SettingKeys.WEEK_START, DEFAULTS[SettingKeys.WEEK_START])
        return value if value in {0, 6} else 0

    def set_week_start(self, day_of_week: int) -> None:
        if day_of_week not in {0, 6}:
            raise ValueError("week_start must be 0 (Monday) or 6 (Sunday)")
        self._repo.set(SettingKeys.WEEK_START, day_of_week)

    def confirm_exit(self) -> bool:
        return self._repo.get_bool(
            SettingKeys.CONFIRM_EXIT, bool(DEFAULTS[SettingKeys.CONFIRM_EXIT])
        )

    def set_confirm_exit(self, enabled: bool) -> None:
        self._repo.set(SettingKeys.CONFIRM_EXIT, bool(enabled))

    # --------------------------------------------------------------- profile

    def display_name(self) -> str:
        profile = self._data.profiles.get_active()
        return profile.display_name if profile else ""

    def set_display_name(self, name: str) -> None:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Your name cannot be empty.")
        self._data.profiles.set_display_name(cleaned)

    # ---------------------------------------------------------- window state

    def window_state(self) -> dict[str, Any]:
        """Stored geometry, or an empty dict when there is none yet."""
        raw = self._repo.get(SettingKeys.WINDOW_STATE, None)
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str) and raw:
            try:
                parsed = json.loads(raw)
            except ValueError:
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return {}

    def set_window_state(self, state: dict[str, Any]) -> None:
        self._repo.set(SettingKeys.WINDOW_STATE, state)

    # ------------------------------------------------------------------ bulk

    # ------------------------------------------------------------- reporting

    def reporting_notice_version(self) -> int:
        return self._repo.get_int(SettingKeys.REPORTING_NOTICE, 0)

    def set_reporting_notice_version(self, version: int) -> None:
        self._repo.set(SettingKeys.REPORTING_NOTICE, int(version))

    def reporting_enabled(self) -> bool:
        """Off until the student has read the notice and said otherwise."""
        return self._repo.get_bool(SettingKeys.REPORTING_ENABLED, False)

    def set_reporting_enabled(self, enabled: bool) -> None:
        self._repo.set(SettingKeys.REPORTING_ENABLED, bool(enabled))

    def account_offered(self) -> bool:
        """Whether the welcome screen has already been answered."""
        return self._repo.get_bool(SettingKeys.ACCOUNT_OFFERED, False)

    def set_account_offered(self, offered: bool = True) -> None:
        self._repo.set(SettingKeys.ACCOUNT_OFFERED, bool(offered))

    def unreadable_from(self) -> int:
        """The earliest revision this version could not read, or 0 for none."""
        return self._repo.get_int(SettingKeys.SYNC_UNREADABLE_FROM, 0)

    def set_unreadable_from(self, revision: int) -> None:
        """Remember, or with 0 forget, where to start pulling again."""
        self._repo.set(SettingKeys.SYNC_UNREADABLE_FROM, int(revision))

    def install_id(self) -> str:
        return self._repo.get_str(SettingKeys.REPORTING_INSTALL_ID, "")

    def set_install_id(self, install_id: str) -> None:
        self._repo.set(SettingKeys.REPORTING_INSTALL_ID, install_id)

    # ----------------------------------------------------------------- bulk

    def all_preferences(self) -> dict[str, Any]:
        """Effective values for every known preference, defaults included."""
        stored = self._repo.get_all()
        return {key: stored.get(key, default) for key, default in DEFAULTS.items()}

    def reset_to_defaults(self) -> None:
        """Restore shipped defaults without touching recorded user data."""
        self._repo.set_many(DEFAULTS)
        logger.info("Preferences reset to defaults")
