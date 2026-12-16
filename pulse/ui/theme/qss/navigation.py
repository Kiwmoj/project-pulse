"""The sidebar, the navigation buttons and the application header.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.
"""

from __future__ import annotations

QSS = r'''
/* ============================== sidebar =========================== */
#Sidebar {
    background-color: $surface;
    border-right: 1px solid $border;
    border-top-left-radius: ${radius_lg}px;
    border-bottom-left-radius: ${radius_lg}px;
}
#Root[maximised="true"] #Sidebar { border-radius: 0px; }
#SidebarFooter { border-top: 1px solid $divider; }
#BrandName {
    font-size: ${fs_heading}px;
    font-weight: 700;
   
    color: $text_primary;
}
#BrandTag { font-size: ${fs_micro}px; color: $text_muted; }

#NavButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: ${radius_md}px;
    color: $text_secondary;
    font-size: ${fs_subheading}px;
    font-weight: 500;
    text-align: left;
    padding: 0px 10px;
    min-height: ${nav_item_height}px;
    max-height: ${nav_item_height}px;
}
/* On the narrow rail the label is gone, so the icon is centred rather than
   left where the text used to begin. */
#NavButton[compact="true"] { padding: 0px; text-align: center; }
#NavButton:hover { background-color: $surface_hover; color: $text_primary; }
#NavButton:checked {
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    color: $text_primary;
    font-weight: 600;
}
/* Keyboard focus stays neutral: an accent ring here would be mistaken
   for the selected page. */
#NavButton:focus { border: 1px solid $border_strong; }
#NavButton:checked:focus { border: 1px solid $accent_border; }

/* ============================== header ============================ */
#HeaderBar {
    background-color: $surface;
    border-bottom: 1px solid $border;
    border-top-right-radius: ${radius_lg}px;
    min-height: ${header_height}px;
    max-height: ${header_height}px;
}
#Root[maximised="true"] #HeaderBar { border-top-right-radius: 0px; }
#HeaderTitle { font-size: ${fs_heading}px; font-weight: 600; color: $text_primary; }
#HeaderMeta  { font-size: ${fs_label}px; color: $text_muted; }

#WindowButton {
    background-color: transparent;
    border: none;
    border-radius: ${radius_sm}px;
    min-width: 30px; max-width: 30px;
    min-height: 26px; max-height: 26px;
}
#WindowButton:hover { background-color: $surface_hover; }
#WindowButton:pressed { background-color: $surface_raised; }
#WindowCloseButton {
    background-color: transparent;
    border: none;
    border-radius: ${radius_sm}px;
    min-width: 30px; max-width: 30px;
    min-height: 26px; max-height: 26px;
}
#WindowCloseButton:hover { background-color: $danger; }
'''
