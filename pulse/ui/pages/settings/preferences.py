"""How PULSE behaves for the person using it."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QPushButton, QWidget

from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.services.settings_service import WEEK_START_CHOICES, SettingsService
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.pages.settings.shared import say, select_data, setting_row, status_label
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.layout_helpers import hbox

logger = get_logger(__name__)


class PreferencesCard(Card):
    """Display name, start page, week start and the exit confirmation."""

    #: The name changed, so greetings elsewhere need re-reading.
    profile_changed = Signal()
    #: A preference other parts of the shell have to react to changed.
    preferences_changed = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        settings: SettingsService,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Preferences",
            "How Pulse behaves for you",
            theme=theme,
            icon_name="user",
            parent=parent,
        )
        self._settings = settings

        self._name_edit = QLineEdit(self)
        self._name_edit.setPlaceholderText("Your name")
        self._name_edit.setMaxLength(60)
        self._name_edit.setMinimumWidth(170)
        self._name_edit.returnPressed.connect(self._save_display_name)

        save_name = QPushButton("Save", self)
        save_name.setObjectName("PrimaryButton")
        save_name.setCursor(Qt.CursorShape.PointingHandCursor)
        save_name.clicked.connect(self._save_display_name)

        name_controls = QWidget(self)
        name_layout = hbox(name_controls, spacing=8)
        name_layout.addWidget(self._name_edit)
        name_layout.addWidget(save_name)

        self.add_widget(
            setting_row(
                "Display name",
                "Used for the greeting on the Command Center.",
                name_controls,
                self,
            )
        )
        self._name_status = status_label(self)
        self.add_widget(self._name_status)

        self._start_page_combo = QComboBox(self)
        for page in NAV_PAGES:
            self._start_page_combo.addItem(page.label, page.key)
        self._start_page_combo.setMinimumWidth(170)
        self._start_page_combo.currentIndexChanged.connect(self._on_start_page_changed)
        self.add_widget(
            setting_row(
                "Start page",
                "The page Pulse opens on.",
                self._start_page_combo,
                self,
            )
        )

        self._week_start_combo = QComboBox(self)
        for label, value in WEEK_START_CHOICES:
            self._week_start_combo.addItem(label, value)
        self._week_start_combo.setMinimumWidth(170)
        self._week_start_combo.currentIndexChanged.connect(self._on_week_start_changed)
        self.add_widget(
            setting_row(
                "Week starts on",
                "Sets the first column of the weekly activity chart.",
                self._week_start_combo,
                self,
            )
        )

        self._confirm_exit = QCheckBox("Ask before closing Pulse", self)
        self._confirm_exit.toggled.connect(self._on_confirm_exit_toggled)
        self.add_widget(
            setting_row(
                "Confirm on exit",
                "Shows a confirmation dialog when you close the window.",
                self._confirm_exit,
                self,
                last=True,
            )
        )

    def reload(self) -> None:
        """Load stored values into the controls without re-triggering writes."""
        select_data(self._start_page_combo, self._settings.start_page())
        select_data(self._week_start_combo, self._settings.week_start())

        self._name_edit.blockSignals(True)
        self._name_edit.setText(self._settings.display_name())
        self._name_edit.blockSignals(False)
        say(self._name_status, "")

        self._confirm_exit.blockSignals(True)
        self._confirm_exit.setChecked(self._settings.confirm_exit())
        self._confirm_exit.blockSignals(False)

    def _save_display_name(self) -> None:
        try:
            self._settings.set_display_name(self._name_edit.text())
        except ValueError as exc:
            say(self._name_status, str(exc))
            return
        except PulseError as exc:
            say(self._name_status, exc.message)
            logger.error("Could not save display name: %s", exc)
            return
        say(self._name_status, "Saved.")
        self.profile_changed.emit()

    def _on_start_page_changed(self, _index: int) -> None:
        key = self._start_page_combo.currentData()
        if isinstance(key, str):
            self._settings.set_start_page(key)

    def _on_week_start_changed(self, _index: int) -> None:
        value = self._week_start_combo.currentData()
        if isinstance(value, int):
            self._settings.set_week_start(value)
            self.preferences_changed.emit()

    def _on_confirm_exit_toggled(self, checked: bool) -> None:
        self._settings.set_confirm_exit(checked)
