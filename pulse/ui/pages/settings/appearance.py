"""How much PULSE fits on screen."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QWidget

from pulse.ui.pages.settings.shared import select_data, setting_row
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.theme.tokens import DENSITY_CHOICES
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.labels import caption


class AppearanceCard(Card):
    """The one look PULSE has, and how tightly it is packed."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(
            "Appearance",
            "How much Pulse fits on screen",
            theme=theme,
            icon_name="palette",
            parent=parent,
        )
        self.theme = theme

        # There is one look and no theme picker. A control that offers a
        # single choice is not a setting, it is a decoration - and Pulse
        # does not ship those. What the look is, is said instead.
        self._theme_description = caption(
            f"{theme.theme.description} The window narrows to a rail of "
            "icons on a small screen, and never opens larger than the display.",
            parent=self,
            wrap=True,
        )
        self.add_widget(self._theme_description)

        self._density_combo = QComboBox(self)
        for label, key in DENSITY_CHOICES:
            self._density_combo.addItem(label, key)
        self._density_combo.setMinimumWidth(170)
        self._density_combo.currentIndexChanged.connect(self._on_density_changed)
        self.add_widget(
            setting_row(
                "Density",
                "Compact reduces spacing and type size, which suits smaller screens.",
                self._density_combo,
                self,
                last=True,
            )
        )

    def reload(self) -> None:
        """Put the stored density in the combo without writing it back."""
        select_data(self._density_combo, self.theme.metrics.key)

    def _on_density_changed(self, _index: int) -> None:
        key = self._density_combo.currentData()
        if isinstance(key, str):
            self.theme.set_density(key)
