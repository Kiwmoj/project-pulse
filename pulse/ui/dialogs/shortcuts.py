"""The keyboard shortcuts, listed where somebody can find them.

PULSE binds a dozen keys and, until this existed, documented none of them in
the application itself: they were in the README, which is not where a student
with their hands on the keyboard is looking. A frameless window makes that
worse, because the usual menu bar that would carry "Help" is not there.

The page list is read from :data:`NAV_PAGES` rather than typed out, for the
same reason the sidebar reads it: the numbers are assigned by position in that
tuple, so a hand-written list here would be wrong the first time a page was
reordered, and a shortcut sheet that lies is worse than none.
"""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QWidget

from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import secondary, styled_label

#: Everything bound outside the numbered page keys. Kept beside
#: ``MainWindow._install_shortcuts``, which is what actually binds them.
GENERAL: tuple[tuple[str, str], ...] = (
    ("Ctrl+K", "Jump to the search box"),
    ("F5", "Redraw the page you are on"),
    ("F1", "Show this list"),
    ("Ctrl+W", "Close PULSE"),
    ("Ctrl+Q", "Close PULSE"),
    ("Alt+F4", "Close PULSE (handled by Windows)"),
)

#: Said under the page list, because a student who counts the sidebar and the
#: sheet will notice one page is missing a number and should not have to guess
#: whether that is a bug.
BEYOND_NINE = (
    "Only the first nine pages have a number. Settings is the tenth and is "
    "opened from the sidebar; Ctrl+0 means \"reset zoom\" nearly everywhere "
    "else, so PULSE leaves it alone."
)

WITHIN = (
    "Inside a dialog, Enter saves and Escape closes without saving. Tab moves "
    "between fields, and a list or a table can be walked with the arrow keys."
)


def page_shortcuts() -> tuple[tuple[str, str], ...]:
    """The numbered page keys, in the order the sidebar assigns them."""
    return tuple(
        (f"Ctrl+{index}", spec.label)
        for index, spec in enumerate(NAV_PAGES[:9], start=1)
    )


class ShortcutsDialog(PulseDialog):
    """A read-only sheet of every key PULSE listens for."""

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(
            theme,
            title="Keyboard shortcuts",
            subtitle="Everything PULSE listens for, and what it does",
            submit_text="Close",
            width=440,
            parent=parent,
        )
        self._cancel.setVisible(False)

        self._section("PAGES", page_shortcuts())
        if len(NAV_PAGES) > 9:
            self.body.addWidget(
                styled_label(BEYOND_NINE, "FieldHint", parent=self, wrap=True)
            )
        self._section("GENERAL", GENERAL)
        self.body.addWidget(secondary(WITHIN, parent=self, wrap=True))

    def _section(self, heading: str, rows: tuple[tuple[str, str], ...]) -> None:
        self.body.addWidget(styled_label(heading, "FieldLabel", parent=self))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(1, 1)
        for row, (keys, what) in enumerate(rows):
            grid.addWidget(styled_label(keys, "MonoText", parent=self), row, 0)
            grid.addWidget(styled_label(what, "InfoValue", parent=self), row, 1)
        self.body.addLayout(grid)
