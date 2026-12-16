"""Applies the design system to a running application.

The manager is the single owner of "what the app currently looks like". It
builds the stylesheet, keeps the Qt palette in step for native dialogs, hands
out theme-coloured icons, and tells interested widgets to repaint when the
user picks a different theme or density.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Final

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

from pulse.core.logging_setup import get_logger
from pulse.services.settings_service import SettingsService
from pulse.ui.theme import icons
from pulse.ui.theme.palette import DEFAULT_THEME_KEY, theme_for_key
from pulse.ui.theme.stylesheet import build_stylesheet
from pulse.ui.theme.tokens import ColorTokens, Metrics, Theme

logger = get_logger(__name__)

#: Preferred UI families, best first. The first one installed wins.
#: Tried in order; the first one installed is used. Windows first because
#: that is where Pulse is usually run, then the macOS system faces, then the
#: families a Linux desktop is likely to have.
FONT_PREFERENCES: Final[tuple[str, ...]] = (
    "Segoe UI Variable Text",
    "Segoe UI",
    "SF Pro Text",
    "Helvetica Neue",
    "Inter",
    "Noto Sans",
    "DejaVu Sans",
)

class ThemeManager(QObject):
    """Owns the active theme and density, and applies them to the app."""

    theme_changed = Signal()

    def __init__(self, app: QApplication, settings: SettingsService) -> None:
        super().__init__(app)
        self._app = app
        self._settings = settings
        self._theme: Theme = theme_for_key(settings.theme_key())
        self._metrics: Metrics = Metrics.for_density(settings.density())
        self._font_family = self._resolve_font_family()

    # ------------------------------------------------------------- accessors

    @property
    def theme(self) -> Theme:
        return self._theme

    @property
    def colors(self) -> ColorTokens:
        return self._theme.colors

    @property
    def metrics(self) -> Metrics:
        return self._metrics

    @property
    def font_family(self) -> str:
        return self._font_family

    @property
    def device_ratio(self) -> float:
        screen = self._app.primaryScreen()
        return float(screen.devicePixelRatio()) if screen is not None else 1.0

    # --------------------------------------------------------------- applying

    def apply(self) -> None:
        """Push the current theme and density onto the application."""
        self._app.setFont(self.base_font())
        self._app.setPalette(self._build_palette())
        self._app.setStyleSheet(build_stylesheet(self._theme, self._metrics))
        icons.clear_cache()
        logger.info("Theme applied: %s / %s", self._theme.key, self._metrics.key)

    def set_theme(self, key: str) -> None:
        """Switch theme, persist the choice and refresh the interface."""
        theme = theme_for_key(key)
        if theme.key == self._theme.key:
            return
        self._theme = theme
        self._settings.set_theme_key(theme.key)
        self.apply()
        self.theme_changed.emit()

    def set_density(self, key: str) -> None:
        metrics = Metrics.for_density(key)
        if metrics.key == self._metrics.key:
            return
        self._metrics = metrics
        self._settings.set_density(metrics.key)
        self.apply()
        self.theme_changed.emit()

    # ------------------------------------------------------------------ fonts

    def base_font(self) -> QFont:
        font = QFont(self._font_family)
        font.setPixelSize(self._metrics.type_scale.body)
        font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
        return font

    def _resolve_font_family(self) -> str:
        return _preferred_font_family() or self._app.font().family()

    # ------------------------------------------------------------------ icons

    def color_for_role(self, role: str) -> str:
        return self.role_color(self._theme, role)

    @staticmethod
    def role_color(theme: object, role: str) -> str:
        """The colour a role names, for a theme that may not be the active one."""
        colors = theme.colors  # type: ignore[attr-defined]
        mapping = {
            "primary": colors.text_primary,
            "secondary": colors.text_secondary,
            "muted": colors.text_muted,
            # An icon is drawn, but it is read like text: the ink, not the fill.
            "accent": colors.accent_ink,
            "accent_fill": colors.accent,
            "on_accent": colors.text_on_accent,
            "success": colors.success,
            "warning": colors.warning,
            "danger": colors.danger,
            "violet": colors.secondary,
            "hue_blue": colors.hue_blue,
            "hue_violet": colors.hue_violet,
            "hue_green": colors.hue_green,
            "hue_amber": colors.hue_amber,
            "hue_rose": colors.hue_rose,
            "hue_teal": colors.hue_teal,
            "hue_slate": colors.hue_slate,
        }
        return mapping.get(role, colors.text_secondary)

    def icon(self, name: str, role: str = "secondary", size: int | None = None) -> QIcon:
        """A theme-coloured icon, sized for the active density by default."""
        return icons.icon(
            name,
            self.color_for_role(role),
            size or self._metrics.icon_size,
            self.device_ratio,
        )

    def pixmap(self, name: str, role: str = "secondary", size: int | None = None) -> QPixmap:
        return icons.pixmap(
            name,
            self.color_for_role(role),
            size or self._metrics.icon_size,
            self.device_ratio,
        )

    def brand_pixmap(self, size: int = 30) -> QPixmap:
        return icons.brand_pixmap(size, self.device_ratio)

    # --------------------------------------------------------------- palettes

    def _build_palette(self) -> QPalette:
        """Keep native-drawn widgets (dialogs, menus) consistent with the theme."""
        c = self.colors
        palette = QPalette()
        roles = {
            QPalette.ColorRole.Window: c.background,
            QPalette.ColorRole.WindowText: c.text_primary,
            QPalette.ColorRole.Base: c.surface_alt,
            QPalette.ColorRole.AlternateBase: c.surface,
            QPalette.ColorRole.Text: c.text_primary,
            QPalette.ColorRole.PlaceholderText: c.text_muted,
            QPalette.ColorRole.Button: c.surface_raised,
            QPalette.ColorRole.ButtonText: c.text_primary,
            QPalette.ColorRole.Highlight: c.accent,
            QPalette.ColorRole.HighlightedText: c.text_on_accent,
            QPalette.ColorRole.ToolTipBase: c.surface_raised,
            QPalette.ColorRole.ToolTipText: c.text_primary,
            QPalette.ColorRole.Link: c.accent,
        }
        for role, value in roles.items():
            palette.setColor(role, QColor(value))
        palette.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c.text_muted)
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(c.text_muted)
        )
        return palette

    # ----------------------------------------------------------------- lookup

    @staticmethod
    def default_theme_key() -> str:
        return DEFAULT_THEME_KEY


@lru_cache(maxsize=1)
def _preferred_font_family() -> str:
    """First installed family from :data:`FONT_PREFERENCES`, cached.

    Enumerating the system font database is slow enough to be worth doing once
    per process rather than once per theme manager.
    """
    installed = set(QFontDatabase.families())
    for family in FONT_PREFERENCES:
        if family in installed:
            return family
    return ""
