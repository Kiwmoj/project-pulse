"""Buttons, text inputs, selectors, checkboxes and scrollbars.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* ============================== buttons =========================== */
QPushButton {
    background-color: $surface_raised;
    border: 1px solid $border_strong;
    border-radius: ${radius_md}px;
    color: $text_primary;
    font-size: ${fs_body}px;
    font-weight: 500;
    padding: 0px 14px;
    min-height: ${control_height}px;
}
QPushButton:hover { background-color: $surface_hover; border-color: $border_strong; }
QPushButton:pressed { background-color: $surface_alt; }
QPushButton:disabled { background-color: $surface_alt; color: $text_muted; border-color: $border; }

#PrimaryButton {
    background-color: $accent;
    border: 1px solid $accent;
    color: $text_on_accent;
    font-weight: 600;
}
#PrimaryButton:hover { background-color: $accent_hover; border-color: $accent_hover; }
#PrimaryButton:pressed { background-color: $accent_pressed; border-color: $accent_pressed; }

#GhostButton {
    background-color: transparent;
    border: 1px solid $border;
    color: $text_secondary;
}
#GhostButton:hover { background-color: $surface_hover; color: $text_primary; border-color: $border_strong; }

/* The same shape as a ghost button, in the colour Pulse uses for anything
   that removes records, so a deletion never looks like an ordinary action. */
#DangerGhostButton {
    background-color: transparent;
    border: 1px solid $danger;
    color: $danger;
}
#DangerGhostButton:hover { background-color: $danger; color: $text_on_accent; }

#QuickAction {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
    color: $text_primary;
    font-size: ${fs_body}px;
    font-weight: 500;
    text-align: left;
    padding: 10px 12px;
}
#QuickAction:hover {
    background-color: $surface_hover;
    border-color: $accent_border;
}
#QuickAction:pressed { background-color: $accent_soft; }

#LinkButton {
    background-color: transparent;
    border: none;
    color: $accent_ink;
    font-size: ${fs_label}px;
    font-weight: 600;
    padding: 2px 4px;
    min-height: 0px;
    text-align: left;
}
#LinkButton:hover { color: $text_primary; text-decoration: underline; }

/* =============================== inputs =========================== */
QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background-color: $surface_alt;
    border: 1px solid $border_strong;
    border-radius: ${radius_md}px;
    color: $text_primary;
    font-size: ${fs_body}px;
    padding: 0px 10px;
    min-height: ${control_height}px;
    selection-background-color: $accent;
    selection-color: $text_on_accent;
}
QPlainTextEdit, QTextEdit { padding: 8px 10px; }
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus, QTextEdit:focus {
    border: 1px solid $accent;
    background-color: $surface;
}
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    color: $text_muted; background-color: $surface;
}

QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox QAbstractItemView {
    background-color: $surface_raised;
    border: 1px solid $border_strong;
    border-radius: ${radius_md}px;
    color: $text_primary;
    padding: 4px;
    outline: none;
    selection-background-color: $accent_soft;
    selection-color: $text_primary;
}
/* Numbers are typed, nudged with the arrow keys or scrolled; the native
   steppers are hidden so every field in a form has the same silhouette.
   Fields that open a picker keep their chevron, which is what it is for. */
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 0px; height: 0px; border: none; background: transparent;
}
QTimeEdit::up-button, QTimeEdit::down-button {
    width: 0px; height: 0px; border: none; background: transparent;
}
QDateEdit::drop-down, QDateTimeEdit::drop-down {
    border: none; width: 24px;
    subcontrol-origin: padding; subcontrol-position: center right;
    image: url($icon_chevron_down);
}

QCheckBox { spacing: 9px; font-size: ${fs_body}px; color: $text_primary; }
QCheckBox::indicator {
    width: 17px; height: 17px;
    border-radius: ${radius_sm}px;
    border: 1px solid $border_strong;
    background-color: $surface_alt;
}
QCheckBox::indicator:hover { border-color: $accent_border; }
QCheckBox::indicator:checked { background-color: $accent; border-color: $accent; }

/* ============================= scrollbars ========================= */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical {
    background: $scrollbar; border-radius: 4px; min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: $scrollbar_hover; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal {
    background: $scrollbar; border-radius: 4px; min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background: $scrollbar_hover; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
'''
