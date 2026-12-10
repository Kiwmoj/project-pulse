"""Application pages.

Every page subclasses :class:`~pulse.ui.pages.base_page.BasePage`, which gives
it a scrollable body, consistent margins and an ``on_show`` hook the window
calls when the page becomes visible.
"""

from pulse.ui.pages.base_page import BasePage
from pulse.ui.pages.command_center import CommandCenterPage
from pulse.ui.pages.module_page import ModulePage
from pulse.ui.pages.settings_page import SettingsPage

__all__ = ["BasePage", "CommandCenterPage", "ModulePage", "SettingsPage"]
