"""The cards the Settings page is made of, one module each.

Settings grew into a single 1,300-line class holding seven unrelated cards:
appearance, preferences, the database, the account, usage reporting, backups
and the About box. Nothing was wrong with any one of them, but the file had
become the place where anything vaguely administrative was added, and a
handler for the reporting card sat forty lines from a handler for backups
with nothing to say to it.

Each card is now a :class:`~pulse.ui.widgets.card.Card` subclass that owns its
own controls, its own status line and its own handlers, and asks for exactly
the services it needs - :class:`AppearanceCard` takes a theme, nothing more.
A card that needs the page to act on its behalf says so with a signal rather
than reaching upwards.

:mod:`pulse.ui.pages.settings_page` is what remains: it builds the cards,
relays their signals to the shell, and refreshes them when the page is shown.
"""

from __future__ import annotations

from pulse.ui.pages.settings.about import AboutCard
from pulse.ui.pages.settings.account import AccountCard
from pulse.ui.pages.settings.appearance import AppearanceCard
from pulse.ui.pages.settings.data import DataCard
from pulse.ui.pages.settings.preferences import PreferencesCard
from pulse.ui.pages.settings.reporting import ReportingCard
from pulse.ui.pages.settings.storage import StorageCard

__all__ = [
    "AboutCard",
    "AccountCard",
    "AppearanceCard",
    "DataCard",
    "PreferencesCard",
    "ReportingCard",
    "StorageCard",
]
