"""The stylesheet, split into one module per group of components.

Each module exposes a ``QSS`` fragment holding only selectors and
``$placeholders``. :data:`SHEETS` is the order they are concatenated in, which
is also their cascade order: later fragments may override earlier ones.
"""

from __future__ import annotations

from pulse.ui.theme.qss import (
    base,
    controls,
    data_display,
    dialogs,
    forms,
    navigation,
    surfaces,
)

#: Fragments in cascade order.
SHEETS: tuple[tuple[str, str], ...] = (
    ("base", base.QSS),
    ("navigation", navigation.QSS),
    ("surfaces", surfaces.QSS),
    ("controls", controls.QSS),
    ("data_display", data_display.QSS),
    ("forms", forms.QSS),
    ("dialogs", dialogs.QSS),
)


def combined() -> str:
    """Every fragment, joined with a banner naming the module it came from."""
    return "\n\n".join(
        f"/* ===== {name} ===== */\n{sheet.strip()}" for name, sheet in SHEETS
    )
