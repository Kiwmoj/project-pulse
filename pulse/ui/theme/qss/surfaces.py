"""Cards, tiles, badges, list rows, dividers and empty states.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* ============================== content =========================== */
#ContentArea { background-color: $background; }
QScrollArea, #PageScroll, #PageScroll > QWidget > QWidget { background-color: transparent; border: none; }

/* =============================== cards ============================ */
#Card {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#Card:hover { border: 1px solid $border_strong; }
#CardFlat {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
}
#CardAccent {
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    border-radius: ${radius_lg}px;
}
#CardTitle { font-size: ${fs_subheading}px; font-weight: 600; color: $text_primary; }
#CardSubtitle { font-size: ${fs_caption}px; color: $text_muted; }

#IconTile {
    background-color: $surface_raised;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
    min-width: ${icon_tile}px; max-width: ${icon_tile}px;
    min-height: ${icon_tile}px; max-height: ${icon_tile}px;
}
#IconTileAccent {
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    border-radius: ${radius_md}px;
    min-width: ${icon_tile}px; max-width: ${icon_tile}px;
    min-height: ${icon_tile}px; max-height: ${icon_tile}px;
}

#StatTile {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
}

#ListRow {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
}
#ListRow:hover { background-color: $surface_hover; border: 1px solid $border_strong; }
#RowTitle { font-size: ${fs_body}px; font-weight: 500; color: $text_primary; }
#RowMeta  { font-size: ${fs_caption}px; color: $text_muted; }

#Badge {
    background-color: $surface_raised;
    border: 1px solid $border_strong;
    border-radius: ${radius_sm}px;
    color: $text_secondary;
    font-size: ${fs_micro}px;
    font-weight: 600;
    padding: 2px 8px;
}
#BadgeAccent {
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    border-radius: ${radius_sm}px;
    color: $accent;
    font-size: ${fs_micro}px;
    font-weight: 600;
    padding: 2px 8px;
}
#BadgeViolet {
    background-color: $secondary_soft;
    border: 1px solid $secondary;
    border-radius: ${radius_sm}px;
    color: $secondary;
    font-size: ${fs_micro}px;
    font-weight: 600;
    padding: 2px 8px;
}
#Divider { background-color: $divider; max-height: 1px; min-height: 1px; border: none; }
#VDivider { background-color: $divider; max-width: 1px; min-width: 1px; border: none; }

/* ---------------------------- empty state ------------------------- */
#EmptyState {
    background-color: $surface_alt;
    border: 1px dashed $border_strong;
    border-radius: ${radius_md}px;
}
#EmptyStateTitle { font-size: ${fs_subheading}px; font-weight: 600; color: $text_secondary; }
#EmptyStateBody  { font-size: ${fs_label}px; color: $text_muted; }
'''
