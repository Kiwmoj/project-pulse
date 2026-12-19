"""Pieces more than one Settings card needs.

These were private helpers at the top and bottom of ``settings_page``. They
are here rather than duplicated because the cards have to agree on what a
labelled row and a status line look like - a settings page whose rows are
laid out two different ways reads as two different pages.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QWidget

from pulse.ui.widgets.labels import caption, styled_label
from pulse.ui.widgets.layout_helpers import hbox, sync_height_for_width, vbox


def status_label(parent: QWidget, *, wrap: bool = False) -> QLabel:
    """A line that reports what just happened, and nothing when nothing has.

    An empty label still takes a line's height, which leaves a gap in the
    middle of a card that reads as a missing control.
    """
    label = caption("", parent=parent, wrap=wrap)
    label.setVisible(False)
    return label


def say(label: QLabel, text: str) -> None:
    """Put ``text`` on a status line, showing or hiding it to match."""
    label.setText(text)
    label.setVisible(bool(text))


def path_field(path: str, parent: QWidget) -> QLineEdit:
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


def setting_row(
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


def select_data(combo: QComboBox, value: object) -> None:
    """Select the item whose userData equals ``value``, muting signals."""
    index = combo.findData(value)
    if index < 0:
        return
    combo.blockSignals(True)
    combo.setCurrentIndex(index)
    combo.blockSignals(False)
