"""Feed rows, the calendar, chips, toolbars and suggestion cards.

One slice of the application stylesheet. ``$name`` placeholders are
filled in by :func:`pulse.ui.theme.stylesheet.build_stylesheet` from the
active theme and density, so no colour or measurement is written here.

Category colours are the deliberate exception: an activity type's hue is data,
not style, so those widgets are tinted from the theme at runtime instead of
being listed here one rule per category.
"""

from __future__ import annotations

QSS = r'''
/* ============================== toolbars ========================== */
#Toolbar {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#ToolbarLabel {
    font-size: ${fs_caption}px;
    font-weight: 600;
    color: $text_muted;
    text-transform: uppercase;
}

#SearchField {
    background-color: $surface_alt;
    border: 1px solid $border_strong;
    border-radius: ${radius_md}px;
    color: $text_primary;
    font-size: ${fs_body}px;
    padding: 0px 10px;
    min-height: ${control_height}px;
}
#SearchField:focus { border: 1px solid $accent; background-color: $surface; }
#SearchField::placeholder { color: $text_muted; }

/* ------------------------------- chips ---------------------------- */
#FilterChip {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_sm}px;
    color: $text_secondary;
    font-size: ${fs_label}px;
    font-weight: 500;
    padding: 5px 11px;
    min-height: 0px;
}
#FilterChip:hover { background-color: $surface_hover; color: $text_primary; border-color: $border_strong; }
#FilterChip:checked {
    background-color: $accent_soft;
    border-color: $accent_border;
    color: $accent_ink;
    font-weight: 600;
}
#FilterChip:focus { border-color: $border_strong; }
#FilterChip:checked:focus { border-color: $accent; }

#CountBadge {
    background-color: $surface_raised;
    border-radius: ${radius_sm}px;
    color: $text_muted;
    font-size: ${fs_micro}px;
    font-weight: 600;
    padding: 1px 6px;
}

/* -------------------------- segmented control --------------------- */
#Segment {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
    padding: 3px;
}
#SegmentButton {
    background-color: transparent;
    border: none;
    border-radius: ${radius_sm}px;
    color: $text_secondary;
    font-size: ${fs_label}px;
    font-weight: 500;
    padding: 5px 12px;
    min-height: 0px;
}
#SegmentButton:hover { color: $text_primary; background-color: $surface_hover; }
#SegmentButton:checked {
    background-color: $surface_raised;
    color: $text_primary;
    font-weight: 600;
}

/* =============================== feed ============================= */
#FeedDayHeading {
    font-size: ${fs_label}px;
    font-weight: 600;
    color: $text_secondary;
}
#FeedDayMeta { font-size: ${fs_caption}px; color: $text_muted; }

#FeedRow {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#FeedRow:hover { border-color: $border_strong; background-color: $surface_alt; }
#FeedTitle { font-size: ${fs_subheading}px; font-weight: 600; color: $text_primary; }
#FeedMeta  { font-size: ${fs_caption}px; color: $text_muted; }
#FeedNote  { font-size: ${fs_label}px; color: $text_secondary; }
#FeedStatValue { font-size: ${fs_body}px; font-weight: 600; color: $text_primary; }
#FeedStatLabel { font-size: ${fs_micro}px; color: $text_muted; text-transform: uppercase; }

#IconButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: ${radius_sm}px;
    padding: 5px;
    min-height: 0px;
}
#IconButton:hover { background-color: $surface_hover; border-color: $border; }
#IconButton:pressed { background-color: $surface_raised; }
#DangerIconButton { background-color: transparent; border: 1px solid transparent; border-radius: ${radius_sm}px; padding: 5px; min-height: 0px; }
#DangerIconButton:hover { background-color: $danger; }

/* ============================== training ========================== */
#PlanCard {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#PlanCard:hover { border-color: $border_strong; }
#PlanTitle { font-size: ${fs_subheading}px; font-weight: 600; color: $text_primary; }
#PlanMeta  { font-size: ${fs_caption}px; color: $text_muted; }
#PlanDescription { font-size: ${fs_label}px; color: $text_secondary; }
#PlanUsage { font-size: ${fs_label}px; font-weight: 500; color: $text_secondary; }
#PlanStatValue { font-size: ${fs_body}px; font-weight: 600; color: $text_primary; }
#PlanStatLabel { font-size: ${fs_micro}px; color: $text_muted; text-transform: uppercase; }

#ExerciseRow {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
}
#ExerciseRow:hover { background-color: $surface_hover; border-color: $border_strong; }
#ExerciseOrdinal {
    background-color: $surface_raised;
    border-radius: ${radius_sm}px;
    color: $text_muted;
    font-size: ${fs_micro}px;
    font-weight: 700;
    min-width: 18px;
    padding: 2px 0px;
    qproperty-alignment: AlignCenter;
}
#ExerciseName   { font-size: ${fs_label}px; font-weight: 600; color: $text_primary; }
#ExerciseDetail { font-size: ${fs_caption}px; color: $text_secondary; }
#ExerciseNote   { font-size: ${fs_caption}px; color: $text_muted; }
#ExerciseScroll, #ExerciseScroll > QWidget > QWidget { background-color: transparent; border: none; }

/* ========================== strength lab ========================= */
#RestTimer {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_md}px;
}
#TimerReadout {
    color: $text_primary;
    font-size: ${fs_display}px;
    font-weight: 700;
}
#TimerReadout[state="done"] { color: $accent_ink; }
#SetRow {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_sm}px;
}
#SetNumber {
    color: $text_muted;
    font-size: ${fs_micro}px;
    font-weight: 700;
    min-width: 22px;
    qproperty-alignment: AlignCenter;
}
#SetSummary { font-size: ${fs_caption}px; color: $text_secondary; }
#CatalogueGroup { font-size: ${fs_caption}px; color: $text_muted; }

/* =========================== achievements ========================= */
#AchievementTile {
    background-color: $surface_alt;
    border: 1px solid $accent_border;
    border-radius: ${radius_lg}px;
}
#AchievementTileLocked {
    background-color: $surface_alt;
    border: 1px dashed $border_strong;
    border-radius: ${radius_lg}px;
}
#AchievementTileLocked:hover, #AchievementTile:hover {
    background-color: $surface_hover;
}
#CollectionSummary { font-size: ${fs_body}px; font-weight: 600; color: $text_primary; }

/* ============================= study mode ========================= */
#FocusTimer {
    background-color: $surface_alt;
    border: 1px solid $accent_border;
    border-radius: ${radius_lg}px;
}

/* ============================== quests ============================ */
/* A quest taken on is bordered like a card in play; a suggestion is
   dashed, because nothing has been decided about it yet. */
#QuestTile {
    background-color: $surface_alt;
    border: 1px solid $border_strong;
    border-radius: ${radius_lg}px;
}
#QuestTileOffer {
    background-color: $surface_alt;
    border: 1px dashed $accent_border;
    border-radius: ${radius_lg}px;
}
#QuestTileDone {
    background-color: $surface_alt;
    border: 1px solid $accent_border;
    border-radius: ${radius_lg}px;
}
#QuestTile:hover, #QuestTileOffer:hover, #QuestTileDone:hover {
    background-color: $surface_hover;
}

/* ============================= calendar =========================== */
#CalendarHeader {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#CalendarDayName { font-size: ${fs_label}px; font-weight: 600; color: $text_secondary; }
#CalendarDayNameToday { font-size: ${fs_label}px; font-weight: 700; color: $accent_ink; }
#CalendarDayDate { font-size: ${fs_caption}px; color: $text_muted; }
#CalendarDayDateToday { font-size: ${fs_caption}px; color: $accent_ink; font-weight: 600; }
#CalendarSurface {
    background-color: $surface;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}

/* ============================= timeline =========================== */
#TimelineTime { font-size: ${fs_label}px; font-weight: 600; color: $text_secondary; }
#TimelineRange { font-size: ${fs_caption}px; color: $text_muted; }
#TimelineGap {
    background-color: transparent;
    border: 1px dashed $border_strong;
    border-radius: ${radius_md}px;
}
#TimelineGapText { font-size: ${fs_caption}px; color: $text_muted; }

/* ============================ suggestions ========================= */
#SuggestionCard {
    background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: ${radius_lg}px;
}
#SuggestionCard:hover { border-color: $accent_border; background-color: $surface_hover; }
#SuggestionTitle { font-size: ${fs_body}px; font-weight: 600; color: $text_primary; }
#SuggestionReason { font-size: ${fs_caption}px; color: $text_secondary; }
#SuggestionWindow { font-size: ${fs_micro}px; font-weight: 600; color: $accent_ink; }

/* ============================== profile =========================== */
#ProfileButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: ${radius_md}px;
    color: $text_primary;
    font-size: ${fs_label}px;
    font-weight: 500;
    padding: 4px 10px 4px 4px;
    text-align: left;
    min-height: 0px;
}
#ProfileButton:hover { background-color: $surface_hover; border-color: $border; }
#ProfileName { font-size: ${fs_label}px; font-weight: 600; color: $text_primary; }
#ProfileRole { font-size: ${fs_micro}px; color: $text_muted; }

/* ============================ notice area ========================= */
/* Hidden unless something has actually happened, so it is styled to be
   noticed when it does appear rather than to sit quietly in the header. */
#NoticeButton {
    background-color: transparent;
    border: 1px solid $warning;
    border-radius: ${radius_md}px;
    color: $warning;
    font-size: ${fs_micro}px;
    font-weight: 700;
    min-height: 0px;
    min-width: 28px;
    padding: 5px 8px;
}
#NoticeButton:hover { background-color: $surface_hover; }
#NoticeButton:focus { background-color: $surface_hover; }

/* ========================== busy indicator ======================== */
#BusyLabel { font-size: ${fs_caption}px; color: $text_secondary; }
'''
