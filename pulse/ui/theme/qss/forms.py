"""Dialog chrome and form fields.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* ============================== dialogs =========================== */
#DialogFrame {
    background-color: $surface;
    border: 1px solid $border_strong;
    border-radius: ${radius_lg}px;
}
#DialogHeader { border-bottom: 1px solid $divider; }
#DialogHeading { font-size: ${fs_heading}px; font-weight: 600; color: $text_primary; }
#DialogSubheading { font-size: ${fs_caption}px; color: $text_muted; }
#DialogFooter { border-top: 1px solid $divider; }

/* =============================== fields =========================== */
#FieldLabel {
    font-size: ${fs_caption}px;
    font-weight: 600;
    color: $text_secondary;
}
#FieldHint { font-size: ${fs_micro}px; color: $text_muted; }
#FieldError { font-size: ${fs_caption}px; color: $danger; font-weight: 500; }
#FieldInvalid, QLineEdit#FieldInvalid, QAbstractSpinBox#FieldInvalid {
    border: 1px solid $danger;
}
#FormBanner {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-left: 3px solid $warning;
    border-radius: ${radius_sm}px;
}
#FormBannerText { font-size: ${fs_caption}px; color: $text_secondary; }
'''
