"""Where the database is, how big it is, and the two things you can do to it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.ui.pages.settings.shared import path_field
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import caption, secondary, styled_label
from pulse.ui.widgets.layout_helpers import divider

logger = get_logger(__name__)


class StorageCard(Card):
    """Facts about the database file, read fresh every time it is shown."""

    #: "Reset preferences" is on this card but belongs to the page: it clears
    #: appearance and preferences, which are two other cards, so the card asks
    #: rather than reaching across.
    reset_requested = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        data: DataContext,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Database",
            "Where your data lives on this device",
            theme=theme,
            icon_name="database",
            parent=parent,
        )
        self._data = data

        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(7)
        self._grid.setColumnStretch(1, 1)
        self.add_layout(self._grid)

        self.add_widget(divider(parent=self))

        # Three full-width buttons need more room than a 1024-pixel window
        # has once the sidebar is taken out, so they wrap rather than run off
        # the right-hand edge where nothing can scroll to them.
        actions = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        open_folder = QPushButton("Open data folder", self)
        open_folder.setObjectName("GhostButton")
        open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        open_folder.clicked.connect(self._open_data_folder)

        compact = QPushButton("Compact database", self)
        compact.setObjectName("GhostButton")
        compact.setCursor(Qt.CursorShape.PointingHandCursor)
        compact.setToolTip("Reclaims unused space. Your records are not changed.")
        compact.clicked.connect(self._compact_database)

        reset = QPushButton("Reset preferences", self)
        reset.setObjectName("GhostButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.setToolTip(
            "Restores appearance and behaviour defaults. Your records are kept."
        )
        reset.clicked.connect(self.reset_requested.emit)

        actions.add_widgets([open_folder, compact, reset])
        self.add_widget(actions)

        self._status = caption("", parent=self, wrap=True)
        self.add_widget(self._status)

        self.refresh()

    def say(self, text: str) -> None:
        """Put a sentence on this card's status line."""
        self._status.setText(text)

    def reload(self) -> None:
        """Re-read the facts and clear whatever the last action reported."""
        self.refresh()
        self._status.setText("")

    def refresh(self) -> None:
        """Re-read database facts and repaint the key/value grid."""
        from pulse.ui.widgets.layout_helpers import clear_layout

        clear_layout(self._grid)
        info = self._data.describe()
        rows: tuple[tuple[str, QWidget], ...] = (
            ("Location", path_field(info.path, self)),
            (
                "Schema version",
                secondary(f"{info.schema_version} of {info.target_schema_version}"),
            ),
            ("Migrations applied", secondary(str(info.migrations_applied))),
            ("File size", secondary(info.size_display)),
            ("Tables", secondary(str(info.table_count))),
            ("Records stored", secondary(str(info.total_records))),
        )
        for row, (key, widget) in enumerate(rows):
            label = styled_label(key, "InfoKey")
            self._grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            widget.setObjectName(widget.objectName() or "InfoValue")
            self._grid.addWidget(widget, row, 1)

    def _open_data_folder(self) -> None:
        folder = Path(str(self._data.db.path)).parent
        if not folder.exists():
            self._status.setText(f"The folder {folder} does not exist yet.")
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self._status.setText(
            f"Opened {folder}"
            if opened
            else f"Could not open {folder}. Copy the path above instead."
        )

    def _compact_database(self) -> None:
        try:
            before = self._data.db.file_size_bytes()
            self._data.db.vacuum()
        except PulseError as exc:
            self._status.setText(exc.message)
            logger.error("Compacting failed: %s", exc)
            return
        after = self._data.db.file_size_bytes()
        self.refresh()
        saved = max(0, before - after)
        self._status.setText(
            f"Database compacted. {saved} bytes reclaimed."
            if saved
            else "Database compacted."
        )
