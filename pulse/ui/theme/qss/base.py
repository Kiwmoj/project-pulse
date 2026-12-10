"""Reset, window chrome and the typographic scale.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* ============================== base ============================== */
QWidget {
    background-color: transparent;
    color: $text_primary;
    font-size: ${fs_body}px;
}
QWidget:disabled { color: $text_muted; }

#WindowFrame {
    background-color: $background;
    border: 1px solid $border_strong;
}
#WindowFrame[maximised="true"] { border: none; }
#Root {
    background-color: $background;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#Root[maximised="true"] { border: none; border-radius: 0px; }

QMainWindow, QDialog { background-color: $background; }

/* ---------------------------- typography -------------------------- */
#DisplayText   { font-size: ${fs_display}px; font-weight: 600; color: $text_primary; }
#TitleText     { font-size: ${fs_title}px;   font-weight: 600; color: $text_primary; }
#HeadingText   { font-size: ${fs_heading}px; font-weight: 600; color: $text_primary; }
#SubheadingText{ font-size: ${fs_subheading}px; font-weight: 500; color: $text_primary; }
#BodyText      { font-size: ${fs_body}px; color: $text_primary; }
#SecondaryText { font-size: ${fs_body}px; color: $text_secondary; }
#MutedText     { font-size: ${fs_label}px; color: $text_muted; }
#CaptionText   { font-size: ${fs_caption}px; color: $text_muted; }
#SectionLabel {
    font-size: ${fs_micro}px;
    font-weight: 600;
    color: $text_muted;
}
#MetricValue { font-size: ${fs_metric}px; font-weight: 600; color: $text_primary; }
#MetricUnit  { font-size: ${fs_label}px; color: $text_secondary; }
#MetricLabel { font-size: ${fs_label}px; font-weight: 500; color: $text_secondary; }
#MonoText {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: ${fs_caption}px;
    color: $text_secondary;
}
'''
