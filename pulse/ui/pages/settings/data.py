"""Backups, CSV export, and deleting what is stored."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QMessageBox,
    QPushButton,
    QWidget,
)

from pulse.core.errors import PulseError
from pulse.services.backup_service import BackupService, ErasePlan, RestorePlan
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.export import write_text
from pulse.ui.pages.settings.shared import say, select_data, status_label
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import secondary
from pulse.ui.widgets.layout_helpers import divider


class DataCard(Card):
    """Write a backup, put one back, export a table, or delete the lot."""

    #: Every record was replaced or removed. The page repaints the database
    #: facts and tells the rest of the shell to re-read; this card cannot see
    #: either of those from here.
    records_replaced = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        backups: BackupService,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Your data",
            "Back it up, put it back, or take it elsewhere",
            theme=theme,
            icon_name="restore",
            parent=parent,
        )
        self.theme = theme
        self._backups = backups

        self.add_widget(
            secondary(
                "A backup is a plain JSON file written where you choose. It "
                "holds every record in this database and nothing else, it "
                "never leaves this computer, and you can read it yourself.",
                parent=self,
                wrap=True,
            )
        )

        actions = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        save = QPushButton("Save a backup", self)
        save.setObjectName("GhostButton")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self.save_backup)

        restore = QPushButton("Restore from a backup", self)
        restore.setObjectName("GhostButton")
        restore.setCursor(Qt.CursorShape.PointingHandCursor)
        restore.setToolTip(
            "Replaces the records in this database. Your current records are "
            "copied to a file first."
        )
        restore.clicked.connect(self.restore_backup)
        actions.add_widgets([save, restore])
        self.add_widget(actions)

        self.add_widget(divider(parent=self))
        self.add_widget(
            secondary(
                "Export a table as CSV to open it in a spreadsheet. The file "
                "holds the rows exactly as they are stored.",
                parent=self,
                wrap=True,
            )
        )
        export_row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        self._table_combo = QComboBox(self)
        self.fill_tables()
        export = QPushButton("Export as CSV", self)
        export.setObjectName("GhostButton")
        export.setCursor(Qt.CursorShape.PointingHandCursor)
        export.clicked.connect(self.export_table)
        export_row.add_widgets([self._table_combo, export])
        self.add_widget(export_row)

        self.add_widget(divider(parent=self))
        self.add_widget(
            secondary(
                "Delete what is stored. Pulse writes a backup of everything "
                "first and tells you where it is, so a deletion can be put "
                "back from Restore above - there is nowhere else it is kept.",
                parent=self,
                wrap=True,
            )
        )
        delete_row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        delete_records = QPushButton("Delete my records", self)
        delete_records.setObjectName("DangerGhostButton")
        delete_records.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_records.setToolTip(
            "Removes everything you have recorded. Your name and your "
            "preferences stay."
        )
        delete_records.clicked.connect(lambda: self.delete_data("records"))

        delete_all = QPushButton("Delete everything", self)
        delete_all.setObjectName("DangerGhostButton")
        delete_all.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_all.setToolTip(
            "Removes your records, your name and your preferences, leaving "
            "Pulse as it was on the first start."
        )
        delete_all.clicked.connect(lambda: self.delete_data("everything"))
        delete_row.add_widgets([delete_records, delete_all])
        self.add_widget(delete_row)

        self._status = status_label(self, wrap=True)
        self.add_widget(self._status)

    def fill_tables(self) -> None:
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
            select_data(self._table_combo, current)
        self._table_combo.blockSignals(False)

    # -------------------------------------------------------------- backups

    def save_backup(self) -> None:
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
            say(self._status, error.message)
            QMessageBox.warning(self, "The backup was not written", error.message)
            return
        say(self._status, f"Backup written to {summary.path} - {summary.summary}.")
        QMessageBox.information(
            self,
            "Backup saved",
            f"{summary.summary} were written to:\n{summary.path}",
        )

    def restore_backup(self) -> None:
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
            say(self._status, error.message)
            QMessageBox.warning(self, "That file was not restored", error.message)
            return

        if not plan.can_restore:
            say(self._status, plan.refusal)
            QMessageBox.warning(self, "That backup cannot be restored", plan.refusal)
            return

        if not self._confirm_restore(plan):
            say(self._status, "Nothing was restored.")
            return

        try:
            result = self._backups.restore(chosen, plan=plan)
        except PulseError as error:
            say(self._status, error.message)
            QMessageBox.critical(self, "The restore did not finish", error.message)
            return

        self.fill_tables()
        say(self._status, result.summary)
        QMessageBox.information(self, "Records restored", result.summary)
        self.records_replaced.emit()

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

    # ------------------------------------------------------------- deleting

    def delete_data(self, scope: str) -> None:
        """Remove what is stored, after a backup and a plain warning."""
        plan = self._backups.erase_plan(scope)
        if plan.total == 0:
            say(self._status, "There is nothing stored to delete.")
            return
        if not self._confirm_delete(plan):
            say(self._status, "Nothing was deleted.")
            return

        try:
            result = self._backups.erase(scope)
        except PulseError as error:
            say(self._status, error.message)
            QMessageBox.critical(self, "Nothing was deleted", error.message)
            return

        note = (
            f"Deleted {result.total} record{'' if result.total == 1 else 's'}. "
            f"A copy of them was written to {result.safety_copy}."
        )
        self.fill_tables()
        say(self._status, note)
        QMessageBox.information(self, "Deleted", note)
        self.records_replaced.emit()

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

    # ------------------------------------------------------------ exporting

    def export_table(self) -> None:
        table = self._table_combo.currentData()
        if not table:
            say(self._status, "There is nothing stored to export yet.")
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
            say(self._status, error.message)
            QMessageBox.warning(self, "The export was not written", error.message)
            return
        rows = max(0, len(text.splitlines()) - 1)
        say(self._status, f"{rows} row{'' if rows == 1 else 's'} written to {written}.")
