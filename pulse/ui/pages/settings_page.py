"""The Settings page.

Every control here is wired to storage: changing it writes to the database
immediately (or on an explicit Save, where a value needs validating) and the
change survives a restart. Nothing on this page is decorative.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QUrl, Qt, Signal, qVersion
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from pulse.config.constants import APP_PHASE, APP_VERSION
from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.services.backup_service import BackupService, ErasePlan, RestorePlan
from pulse.services.settings_service import WEEK_START_CHOICES, SettingsService
from pulse.ui.export import write_text
from pulse.ui.navigation import NAV_PAGES, PageSpec
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.theme.tokens import DENSITY_CHOICES
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import divider, hbox, sync_height_for_width, vbox
from pulse.ui.widgets.section import PageHeader
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.pages.base_page import BasePage

logger = get_logger(__name__)


def _status_label(parent: QWidget, *, wrap: bool = False) -> QLabel:
    """A line that reports what just happened, and nothing when nothing has.

    An empty label still takes a line's height, which leaves a gap in the
    middle of a card that reads as a missing control.
    """
    label = caption("", parent=parent, wrap=wrap)
    label.setVisible(False)
    return label


def _say(label: QLabel, text: str) -> None:
    """Put ``text`` on a status line, showing or hiding it to match."""
    label.setText(text)
    label.setVisible(bool(text))


class SettingsPage(BasePage):
    """Appearance, preferences, storage facts and application information."""

    #: A preference that other parts of the shell need to react to changed.
    preferences_changed = Signal()
    #: The profile name changed, so greetings need re-reading.
    profile_changed = Signal()
    #: Records were replaced wholesale by a restore: everything must re-read.
    data_restored = Signal()

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        settings: SettingsService,
        data: DataContext,
        *,
        backups: BackupService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec, theme, parent=parent)
        self._settings = settings
        self._data = data
        self._backups = backups or BackupService(data)

        self.add_widget(
            PageHeader(
                "Settings",
                description=(
                    "Appearance and preferences are stored in your local Pulse database "
                    "and applied the moment you change them."
                ),
                eyebrow="Settings",
                shell=self._spec,
                parent=self,
            )
        )
        self.add_widget(self._build_appearance_card())
        self.add_widget(self._build_preferences_card())
        self.add_widget(self._build_storage_card())
        self.add_widget(self._build_data_card())
        self.add_widget(self._build_about_card())
        self.add_stretch()

        self._sync_controls()

    # ------------------------------------------------------------ appearance

    def _build_appearance_card(self) -> Card:
        card = Card(
            "Appearance",
            "How much Pulse fits on screen",
            theme=self.theme,
            icon_name="palette",
            parent=self,
        )

        # There is one look and no theme picker. A control that offers a
        # single choice is not a setting, it is a decoration - and Pulse
        # does not ship those. What the look is, is said instead.
        self._theme_description = caption(
            f"{self.theme.theme.description} The window narrows to a rail of "
            "icons on a small screen, and never opens larger than the display.",
            parent=card,
            wrap=True,
        )
        card.add_widget(self._theme_description)

        self._density_combo = QComboBox(card)
        for label, key in DENSITY_CHOICES:
            self._density_combo.addItem(label, key)
        self._density_combo.setMinimumWidth(170)
        self._density_combo.currentIndexChanged.connect(self._on_density_changed)
        card.add_widget(
            _setting_row(
                "Density",
                "Compact reduces spacing and type size, which suits smaller screens.",
                self._density_combo,
                card,
                last=True,
            )
        )
        return card

    def _on_density_changed(self, _index: int) -> None:
        key = self._density_combo.currentData()
        if isinstance(key, str):
            self.theme.set_density(key)

    # ----------------------------------------------------------- preferences

    def _build_preferences_card(self) -> Card:
        card = Card(
            "Preferences",
            "How Pulse behaves for you",
            theme=self.theme,
            icon_name="user",
            parent=self,
        )

        self._name_edit = QLineEdit(card)
        self._name_edit.setPlaceholderText("Your name")
        self._name_edit.setMaxLength(60)
        self._name_edit.setMinimumWidth(170)
        self._name_edit.returnPressed.connect(self._save_display_name)

        save_name = QPushButton("Save", card)
        save_name.setObjectName("PrimaryButton")
        save_name.setCursor(Qt.CursorShape.PointingHandCursor)
        save_name.clicked.connect(self._save_display_name)

        name_controls = QWidget(card)
        name_layout = hbox(name_controls, spacing=8)
        name_layout.addWidget(self._name_edit)
        name_layout.addWidget(save_name)

        card.add_widget(
            _setting_row(
                "Display name",
                "Used for the greeting on the Command Center.",
                name_controls,
                card,
            )
        )
        self._name_status = _status_label(card)
        card.add_widget(self._name_status)

        self._start_page_combo = QComboBox(card)
        for page in NAV_PAGES:
            self._start_page_combo.addItem(page.label, page.key)
        self._start_page_combo.setMinimumWidth(170)
        self._start_page_combo.currentIndexChanged.connect(self._on_start_page_changed)
        card.add_widget(
            _setting_row(
                "Start page",
                "The page Pulse opens on.",
                self._start_page_combo,
                card,
            )
        )

        self._week_start_combo = QComboBox(card)
        for label, value in WEEK_START_CHOICES:
            self._week_start_combo.addItem(label, value)
        self._week_start_combo.setMinimumWidth(170)
        self._week_start_combo.currentIndexChanged.connect(self._on_week_start_changed)
        card.add_widget(
            _setting_row(
                "Week starts on",
                "Sets the first column of the weekly activity chart.",
                self._week_start_combo,
                card,
            )
        )

        self._confirm_exit = QCheckBox("Ask before closing Pulse", card)
        self._confirm_exit.toggled.connect(self._on_confirm_exit_toggled)
        card.add_widget(
            _setting_row(
                "Confirm on exit",
                "Shows a confirmation dialog when you close the window.",
                self._confirm_exit,
                card,
                last=True,
            )
        )
        return card

    def _save_display_name(self) -> None:
        try:
            self._settings.set_display_name(self._name_edit.text())
        except ValueError as exc:
            _say(self._name_status, str(exc))
            return
        except PulseError as exc:
            _say(self._name_status, exc.message)
            logger.error("Could not save display name: %s", exc)
            return
        _say(self._name_status, "Saved.")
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

    # --------------------------------------------------------------- storage

    def _build_storage_card(self) -> Card:
        card = Card(
            "Database",
            "Where your data lives on this device",
            theme=self.theme,
            icon_name="database",
            parent=self,
        )

        self._storage_grid = QGridLayout()
        self._storage_grid.setContentsMargins(0, 0, 0, 0)
        self._storage_grid.setHorizontalSpacing(18)
        self._storage_grid.setVerticalSpacing(7)
        self._storage_grid.setColumnStretch(1, 1)
        card.add_layout(self._storage_grid)

        card.add_widget(divider(parent=card))

        # Three full-width buttons need more room than a 1024-pixel window
        # has once the sidebar is taken out, so they wrap rather than run off
        # the right-hand edge where nothing can scroll to them.
        actions = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=card)
        open_folder = QPushButton("Open data folder", card)
        open_folder.setObjectName("GhostButton")
        open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        open_folder.clicked.connect(self._open_data_folder)

        compact = QPushButton("Compact database", card)
        compact.setObjectName("GhostButton")
        compact.setCursor(Qt.CursorShape.PointingHandCursor)
        compact.setToolTip("Reclaims unused space. Your records are not changed.")
        compact.clicked.connect(self._compact_database)

        reset = QPushButton("Reset preferences", card)
        reset.setObjectName("GhostButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.setToolTip("Restores appearance and behaviour defaults. Your records are kept.")
        reset.clicked.connect(self._reset_preferences)

        actions.add_widgets([open_folder, compact, reset])
        card.add_widget(actions)

        self._storage_status = caption("", parent=card, wrap=True)
        card.add_widget(self._storage_status)

        self._refresh_storage()
        return card

    def _refresh_storage(self) -> None:
        """Re-read database facts and repaint the key/value grid."""
        from pulse.ui.widgets.layout_helpers import clear_layout

        clear_layout(self._storage_grid)
        info = self._data.describe()
        rows: tuple[tuple[str, QWidget], ...] = (
            ("Location", _path_field(info.path, self)),
            ("Schema version", secondary(f"{info.schema_version} of {info.target_schema_version}")),
            ("Migrations applied", secondary(str(info.migrations_applied))),
            ("File size", secondary(info.size_display)),
            ("Tables", secondary(str(info.table_count))),
            ("Records stored", secondary(str(info.total_records))),
        )
        for row, (key, widget) in enumerate(rows):
            label = styled_label(key, "InfoKey")
            self._storage_grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            widget.setObjectName(widget.objectName() or "InfoValue")
            self._storage_grid.addWidget(widget, row, 1)

    def _open_data_folder(self) -> None:
        folder = Path(str(self._data.db.path)).parent
        if not folder.exists():
            self._storage_status.setText(f"The folder {folder} does not exist yet.")
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self._storage_status.setText(
            f"Opened {folder}" if opened else f"Could not open {folder}. Copy the path above instead."
        )

    def _compact_database(self) -> None:
        try:
            before = self._data.db.file_size_bytes()
            self._data.db.vacuum()
        except PulseError as exc:
            self._storage_status.setText(exc.message)
            logger.error("Compacting failed: %s", exc)
            return
        after = self._data.db.file_size_bytes()
        self._refresh_storage()
        saved = max(0, before - after)
        self._storage_status.setText(
            f"Database compacted. {saved} bytes reclaimed." if saved else "Database compacted."
        )

    def _reset_preferences(self) -> None:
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
        self._sync_controls()
        self.preferences_changed.emit()
        self._storage_status.setText("Preferences restored to defaults.")

    # ----------------------------------------------------------------- about

    # ------------------------------------------------------------- your data

    def _build_data_card(self) -> Card:
        card = Card(
            "Your data",
            "Back it up, put it back, or take it elsewhere",
            theme=self.theme,
            icon_name="restore",
            parent=self,
        )
        card.add_widget(
            secondary(
                "A backup is a plain JSON file written where you choose. It "
                "holds every record in this database and nothing else, it "
                "never leaves this computer, and you can read it yourself.",
                parent=card,
                wrap=True,
            )
        )

        actions = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=card)
        save = QPushButton("Save a backup", card)
        save.setObjectName("GhostButton")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self._save_backup)

        restore = QPushButton("Restore from a backup", card)
        restore.setObjectName("GhostButton")
        restore.setCursor(Qt.CursorShape.PointingHandCursor)
        restore.setToolTip(
            "Replaces the records in this database. Your current records are "
            "copied to a file first."
        )
        restore.clicked.connect(self._restore_backup)
        actions.add_widgets([save, restore])
        card.add_widget(actions)

        card.add_widget(divider(parent=card))
        card.add_widget(
            secondary(
                "Export a table as CSV to open it in a spreadsheet. The file "
                "holds the rows exactly as they are stored.",
                parent=card,
                wrap=True,
            )
        )
        export_row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=card)
        self._table_combo = QComboBox(card)
        self._fill_tables()
        export = QPushButton("Export as CSV", card)
        export.setObjectName("GhostButton")
        export.setCursor(Qt.CursorShape.PointingHandCursor)
        export.clicked.connect(self._export_table)
        export_row.add_widgets([self._table_combo, export])
        card.add_widget(export_row)

        card.add_widget(divider(parent=card))
        card.add_widget(
            secondary(
                "Delete what is stored. Pulse writes a backup of everything "
                "first and tells you where it is, so a deletion can be put "
                "back from Restore above - there is nowhere else it is kept.",
                parent=card,
                wrap=True,
            )
        )
        delete_row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=card)
        delete_records = QPushButton("Delete my records", card)
        delete_records.setObjectName("DangerGhostButton")
        delete_records.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_records.setToolTip(
            "Removes everything you have recorded. Your name and your "
            "preferences stay."
        )
        delete_records.clicked.connect(lambda: self._delete_data("records"))

        delete_all = QPushButton("Delete everything", card)
        delete_all.setObjectName("DangerGhostButton")
        delete_all.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_all.setToolTip(
            "Removes your records, your name and your preferences, leaving "
            "Pulse as it was on the first start."
        )
        delete_all.clicked.connect(lambda: self._delete_data("everything"))
        delete_row.add_widgets([delete_records, delete_all])
        card.add_widget(delete_row)

        self._data_status = _status_label(card, wrap=True)
        card.add_widget(self._data_status)
        return card

    def _fill_tables(self) -> None:
        """Offer the tables that actually hold something."""
        counts = self._backups.table_counts()
        current = self._table_combo.currentData()
        self._table_combo.blockSignals(True)
        self._table_combo.clear()
        for name, count in counts.items():
            if not count:
                continue
            rows = "row" if count == 1 else "rows"
            self._table_combo.addItem(f"{name} ({count} {rows})", name)
        if self._table_combo.count() == 0:
            self._table_combo.addItem("Nothing stored yet", None)
            self._table_combo.setEnabled(False)
        else:
            self._table_combo.setEnabled(True)
            _select_data(self._table_combo, current)
        self._table_combo.blockSignals(False)

    def _save_backup(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        chosen, _filter = QFileDialog.getSaveFileName(
            self,
            "Save a backup",
            str(Path.home() / "Documents" / f"pulse-backup-{stamp}.json"),
            "Pulse backup (*.json)",
        )
        if not chosen:
            return
        try:
            summary = self._backups.write_backup(chosen)
        except PulseError as error:
            _say(self._data_status, error.message)
            QMessageBox.warning(self, "The backup was not written", error.message)
            return
        _say(self._data_status, 
            f"Backup written to {summary.path} - {summary.summary}."
        )
        QMessageBox.information(
            self,
            "Backup saved",
            f"{summary.summary} were written to:\n{summary.path}",
        )

    def _restore_backup(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            "Choose a backup to restore",
            str(Path.home() / "Documents"),
            "Pulse backup (*.json)",
        )
        if not chosen:
            return
        try:
            plan = self._backups.read_plan(chosen)
        except PulseError as error:
            _say(self._data_status, error.message)
            QMessageBox.warning(self, "That file was not restored", error.message)
            return

        if not plan.can_restore:
            _say(self._data_status, plan.refusal)
            QMessageBox.warning(self, "That backup cannot be restored", plan.refusal)
            return

        if not self._confirm_restore(plan):
            _say(self._data_status, "Nothing was restored.")
            return

        try:
            result = self._backups.restore(chosen, plan=plan)
        except PulseError as error:
            _say(self._data_status, error.message)
            QMessageBox.critical(self, "The restore did not finish", error.message)
            return

        self._refresh_storage()
        self._fill_tables()
        _say(self._data_status, result.summary)
        QMessageBox.information(self, "Records restored", result.summary)
        self.data_restored.emit()
        self.preferences_changed.emit()

    def _confirm_restore(self, plan: RestorePlan) -> bool:
        """Say exactly what will happen before anything is replaced."""
        current = sum(self._backups.table_counts().values())
        lines = [
            f"This will replace the {current} record"
            f"{'' if current == 1 else 's'} in your database with the "
            f"{plan.summary.total_records} in {plan.summary.path.name}.",
            "",
            f"Written: {plan.summary.created_at}",
            f"Holds: {plan.summary.summary}",
            "",
            "Your current records will be copied to a backup file first, and "
            "the folder will be named when it is done.",
        ]
        if plan.has_losses:
            lines.extend(["", plan.loss_note])
        answer = QMessageBox.question(
            self,
            "Restore from this backup?",
            "\n".join(lines),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _delete_data(self, scope: str) -> None:
        """Remove what is stored, after a backup and a plain warning."""
        plan = self._backups.erase_plan(scope)
        if plan.total == 0:
            _say(self._data_status, "There is nothing stored to delete.")
            return
        if not self._confirm_delete(plan):
            _say(self._data_status, "Nothing was deleted.")
            return

        try:
            result = self._backups.erase(scope)
        except PulseError as error:
            _say(self._data_status, error.message)
            QMessageBox.critical(self, "Nothing was deleted", error.message)
            return

        note = (
            f"Deleted {result.total} record{'' if result.total == 1 else 's'}. "
            f"A copy of them was written to {result.safety_copy}."
        )
        self._refresh_storage()
        self._fill_tables()
        _say(self._data_status, note)
        QMessageBox.information(self, "Deleted", note)
        self.data_restored.emit()
        self.preferences_changed.emit()

    def _confirm_delete(self, plan: ErasePlan) -> bool:
        """Say what goes, and what it would take to get it back."""
        listed = ", ".join(
            f"{plan.counts[name]} {name.replace('_', ' ')}" for name in plan.tables
        )
        what = (
            "everything stored, including your name and your preferences"
            if plan.scope == "everything"
            else "everything you have recorded"
        )
        lines = [
            f"This deletes {what}: {plan.total} record"
            f"{'' if plan.total == 1 else 's'} in all.",
            "",
            listed,
            "",
            "A backup of all of it is written first, and Pulse will tell you "
            "where. After that the only way back is Restore from a backup.",
        ]
        return confirm(
            self.theme,
            title="Delete this data?",
            question="\n".join(lines),
            confirm_text="Delete",
            parent=self,
        )

    def _export_table(self) -> None:
        table = self._table_combo.currentData()
        if not table:
            _say(self._data_status, "There is nothing stored to export yet.")
            return
        chosen, _filter = QFileDialog.getSaveFileName(
            self,
            "Export as CSV",
            str(Path.home() / "Documents" / f"pulse-{table}.csv"),
            "CSV (*.csv)",
        )
        if not chosen:
            return
        try:
            text = self._backups.table_csv(table)
            written = write_text(chosen, text)
        except PulseError as error:
            _say(self._data_status, error.message)
            QMessageBox.warning(self, "The export was not written", error.message)
            return
        rows = max(0, len(text.splitlines()) - 1)
        _say(self._data_status, 
            f"{rows} row{'' if rows == 1 else 's'} written to {written}."
        )

    def _build_about_card(self) -> Card:
        card = Card(
            "About Pulse",
            "Build and runtime information",
            theme=self.theme,
            icon_name="info",
            parent=self,
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)

        facts = (
            ("Version", APP_VERSION),
            ("Development stage", APP_PHASE),
            ("Python", sys.version.split()[0]),
            ("PySide6", pyside_version),
            ("Qt", qVersion()),
        )
        for row, (key, value) in enumerate(facts):
            grid.addWidget(styled_label(key, "InfoKey", parent=card), row, 0)
            grid.addWidget(styled_label(value, "InfoValue", parent=card), row, 1)
        card.add_layout(grid)

        card.add_widget(
            caption(
                "Pulse runs entirely on this computer. It makes no network requests, and "
                "every record stays in the local database shown above.",
                parent=card,
                wrap=True,
            )
        )
        return card

    # ----------------------------------------------------------------- state

    def _sync_controls(self) -> None:
        """Load stored values into the controls without re-triggering writes."""
        _select_data(self._density_combo, self.theme.metrics.key)
        _select_data(self._start_page_combo, self._settings.start_page())
        _select_data(self._week_start_combo, self._settings.week_start())

        self._name_edit.blockSignals(True)
        self._name_edit.setText(self._settings.display_name())
        self._name_edit.blockSignals(False)
        _say(self._name_status, "")

        self._confirm_exit.blockSignals(True)
        self._confirm_exit.setChecked(self._settings.confirm_exit())
        self._confirm_exit.blockSignals(False)

    def on_show(self) -> None:
        self._sync_controls()
        self._refresh_storage()
        self._storage_status.setText("")


# --------------------------------------------------------------------- helpers


def _path_field(path: str, parent: QWidget) -> QLineEdit:
    """A read-only field holding a file path.

    A label cannot wrap a path - there are no spaces in one to break at - so
    a deeply nested folder would set a minimum width for the whole page and
    push the rest of Settings out of a narrow window. A field scrolls
    instead, and the whole path can still be selected and copied.
    """
    field = QLineEdit(path, parent)
    field.setObjectName("PathField")
    field.setReadOnly(True)
    field.setCursorPosition(0)
    field.setToolTip(path)
    return field


def _setting_row(
    name: str,
    hint: str,
    control: QWidget,
    parent: QWidget,
    *,
    last: bool = False,
) -> QWidget:
    """A labelled row: name and hint on the left, the control on the right."""
    row = QWidget(parent)
    if not last:
        row.setObjectName("SettingRow")
    layout = hbox(row, margins=(0, 4, 0, 10 if not last else 0), spacing=16)

    text_column = vbox(spacing=2)
    text_column.addWidget(styled_label(name, "SettingName", parent=row))
    text_column.addWidget(styled_label(hint, "SettingHint", parent=row, wrap=True))
    layout.addLayout(text_column, 1)

    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignTop)
    sync_height_for_width(row)
    return row


def _select_data(combo: QComboBox, value: object) -> None:
    """Select the item whose userData equals ``value``, muting signals."""
    index = combo.findData(value)
    if index < 0:
        return
    combo.blockSignals(True)
    combo.setCurrentIndex(index)
    combo.blockSignals(False)
