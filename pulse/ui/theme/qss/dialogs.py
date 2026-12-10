"""Tooltips, dialog chrome and the settings rows.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* =========================== dialogs, tips ======================== */
QToolTip {
    background-color: $surface_raised;
    border: 1px solid $border_strong;
    border-radius: ${radius_sm}px;
    color: $text_primary;
    font-size: ${fs_label}px;
    padding: 5px 8px;
}
QMessageBox { background-color: $surface; }
QMessageBox QLabel { color: $text_primary; font-size: ${fs_body}px; }
QDialog #DialogTitle { font-size: ${fs_heading}px; font-weight: 600; }

#SettingRow { border-bottom: 1px solid $divider; }
#SettingName { font-size: ${fs_body}px; font-weight: 500; color: $text_primary; }
#SettingHint { font-size: ${fs_caption}px; color: $text_muted; }
#InfoKey   { font-size: ${fs_label}px; color: $text_muted; }
#InfoValue { font-size: ${fs_label}px; color: $text_secondary; font-weight: 500; }
'''
