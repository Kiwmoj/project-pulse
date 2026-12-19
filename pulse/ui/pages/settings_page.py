"""The Settings page: seven cards and the wiring between them.

Every control here is wired to storage: changing it writes to the database
immediately (or on an explicit Save, where a value needs validating) and the
change survives a restart. Nothing on this page is decorative.

The cards themselves live in :mod:`pulse.ui.pages.settings`, one module each.
What is left here is what genuinely belongs to the page rather than to any one
card: building them in order, relaying their signals to the shell, refreshing
them when the page is shown, and the two jobs that cross cards - resetting
preferences, which clears controls on two other cards, and a restore, which
replaces every record and so makes the database facts stale.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMessageBox, QWidget

from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.account_service import AccountService
from pulse.services.backup_service import BackupService
from pulse.services.settings_service import SettingsService
from pulse.services.telemetry_service import TelemetryService
from pulse.ui.navigation import PageSpec
from pulse.ui.pages.base_page import BasePage
from pulse.ui.pages.settings import (
    AboutCard,
    AccountCard,
    AppearanceCard,
    DataCard,
    PreferencesCard,
    ReportingCard,
    StorageCard,
)
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.section import PageHeader

logger = get_logger(__name__)


class SettingsPage(BasePage):
    """Appearance, preferences, storage facts and application information."""

    #: A preference that other parts of the shell need to react to changed.
    preferences_changed = Signal()
    #: The profile name changed, so greetings need re-reading.
    profile_changed = Signal()
    #: Records were replaced wholesale by a restore: everything must re-read.
    data_restored = Signal()
    #: Signed in or out. The shell's footer says where the records are, and
    #: has to stop saying "all data stored on this device" once that is false.
    account_changed = Signal()

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        settings: SettingsService,
        data: DataContext,
        *,
        backups: BackupService | None = None,
        accounts: AccountService | None = None,
        telemetry: TelemetryService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec, theme, parent=parent)
        self._settings = settings
        self._data = data
        self._backups = backups or BackupService(data)
        self._accounts = accounts
        self._telemetry = telemetry

        self.add_widget(
            PageHeader(
                "Settings",
                description=(
                    "Appearance and preferences are stored in your local Pulse "
                    "database and applied the moment you change them. An "
                    "account and usage reports are both optional and both off "
                    "until you turn them on."
                ),
                eyebrow="Settings",
                shell=self._spec,
                parent=self,
            )
        )

        self.appearance_card = AppearanceCard(theme, parent=self)
        self.add_widget(self.appearance_card)

        self.preferences_card = PreferencesCard(theme, settings, parent=self)
        self.preferences_card.profile_changed.connect(self.profile_changed)
        self.preferences_card.preferences_changed.connect(self.preferences_changed)
        self.add_widget(self.preferences_card)

        self.storage_card = StorageCard(theme, data, parent=self)
        self.storage_card.reset_requested.connect(self._reset_preferences)
        self.add_widget(self.storage_card)

        #: Both are None when PULSE is built without them, and the card is
        #: then not built either - an account card with nothing behind it
        #: would be a row of buttons that cannot do anything.
        self.account_card: AccountCard | None = None
        if accounts is not None:
            self.account_card = AccountCard(theme, accounts, parent=self)
            self.account_card.account_changed.connect(self.account_changed)
            self.add_widget(self.account_card)

        self.reporting_card: ReportingCard | None = None
        if telemetry is not None:
            self.reporting_card = ReportingCard(
                theme, telemetry, accounts=accounts, parent=self
            )
            self.add_widget(self.reporting_card)

        self.data_card = DataCard(theme, self._backups, parent=self)
        self.data_card.records_replaced.connect(self._records_replaced)
        self.add_widget(self.data_card)

        self.about_card = AboutCard(theme, parent=self)
        self.add_widget(self.about_card)
        self.add_stretch()

        self._reload_cards()

    # ----------------------------------------------------------------- state

    def _reload_cards(self) -> None:
        """Put stored values into the controls without re-triggering writes."""
        self.appearance_card.reload()
        self.preferences_card.reload()

    def on_show(self) -> None:
        self._reload_cards()
        self.storage_card.reload()

    # --------------------------------------------------------- across cards

    def _reset_preferences(self) -> None:
        """Asked for by the database card; clears two others and the theme."""
        confirmed = QMessageBox.question(
            self,
            "Reset preferences",
            "Restore the default theme, density and behaviour?\n\n"
            "Your recorded data - activities, schedule, workouts and journal entries - "
            "will not be touched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return
        self._settings.reset_to_defaults()
        self.theme.set_theme(self._settings.theme_key())
        self.theme.set_density(self._settings.density())
        self._reload_cards()
        self.preferences_changed.emit()
        self.storage_card.say("Preferences restored to defaults.")

    def _records_replaced(self) -> None:
        """A restore or a deletion replaced everything that is stored."""
        self.storage_card.refresh()
        self.data_restored.emit()
        self.preferences_changed.emit()
