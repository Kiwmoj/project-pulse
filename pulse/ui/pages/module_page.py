"""The page used by modules that are not built yet.

This is deliberately not a stub with disabled buttons. It states what the
module will do, which phase delivers it, and offers the one action that is
real today: going back to the parts of Pulse that work.
"""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.navigation import COMMAND_CENTER, PageSpec
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.labels import badge, caption, secondary
from pulse.ui.widgets.layout_helpers import hbox
from pulse.ui.widgets.section import PageHeader
from pulse.ui.pages.base_page import BasePage


class ModulePage(BasePage):
    """Professional empty state for a module scheduled for a later phase."""

    def __init__(
        self,
        spec: PageSpec,
        theme: ThemeManager,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(spec, theme, parent=parent)

        header = PageHeader(
            spec.title,
            description=spec.subtitle,
            eyebrow="Module",
            shell=spec,
            parent=self,
        )
        self.add_widget(header)

        card = Card(
            f"{spec.label} module",
            "Not implemented in this build",
            theme=theme,
            icon_name=spec.icon,
            parent=self,
        )
        if spec.phase:
            card.set_action(badge(spec.phase, variant="violet", parent=card))

        card.add_widget(secondary(spec.summary, parent=card, wrap=True))
        card.add_widget(
            EmptyState(
                "Planned for this module",
                "These are the capabilities this page will gain. "
                "Nothing here is active yet, so no controls are shown.",
                theme=theme,
                icon_name="layers",
                bullets=spec.planned,
                compact=True,
                parent=card,
            )
        )
        card.add_widget(
            caption(
                "Your data model already reserves storage for this module, so "
                "enabling it later will not migrate or discard anything you record now.",
                parent=card,
                wrap=True,
            )
        )

        actions = hbox(spacing=8)
        back = QPushButton("Go to Command Center", self)
        back.setObjectName("GhostButton")
        back.clicked.connect(lambda: self.navigate_requested.emit(COMMAND_CENTER.key))
        actions.addWidget(back)
        actions.addStretch(1)
        card.add_layout(actions)

        self.add_widget(card)
        self.add_stretch()
