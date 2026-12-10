"""Small layout utilities used throughout the interface."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def vbox(
    parent: QWidget | None = None,
    *,
    margins: tuple[int, int, int, int] | int = 0,
    spacing: int = 0,
) -> QVBoxLayout:
    layout = QVBoxLayout(parent)
    _configure(layout, margins, spacing)
    return layout


def hbox(
    parent: QWidget | None = None,
    *,
    margins: tuple[int, int, int, int] | int = 0,
    spacing: int = 0,
) -> QHBoxLayout:
    layout = QHBoxLayout(parent)
    _configure(layout, margins, spacing)
    return layout


def _configure(
    layout: QBoxLayout,
    margins: tuple[int, int, int, int] | int,
    spacing: int,
) -> None:
    if isinstance(margins, int):
        layout.setContentsMargins(margins, margins, margins, margins)
    else:
        layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)


def spacer(
    *,
    horizontal: bool = False,
    vertical: bool = False,
) -> QWidget:
    """An invisible widget that soaks up free space in a layout."""
    widget = QWidget()
    widget.setSizePolicy(
        QSizePolicy.Policy.Expanding if horizontal else QSizePolicy.Policy.Minimum,
        QSizePolicy.Policy.Expanding if vertical else QSizePolicy.Policy.Minimum,
    )
    return widget


def divider(*, vertical: bool = False, parent: QWidget | None = None) -> QFrame:
    """A one-pixel rule in the theme's divider colour."""
    line = QFrame(parent)
    line.setObjectName("VDivider" if vertical else "Divider")
    if vertical:
        line.setFixedWidth(1)
        line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    else:
        line.setFixedHeight(1)
        line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line


def clear_layout(layout: QLayout) -> None:
    """Remove and delete every item in ``layout``, recursively.

    Dashboard sections are rebuilt from a fresh snapshot rather than patched,
    so they need a reliable way to drop their previous contents.
    """
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            clear_layout(child)
            child.deleteLater()


def sync_height_for_width(widget: QWidget) -> bool:
    """Advertise height-for-width only when the widget's layout can supply it.

    A container holding word-wrapped text must tell its parent layout that its
    height depends on its width, or the text is laid out at a guessed height
    and clipped. Qt reads that from the size policy and then asks the
    *layout*, so the flag must never be set on a container whose layout has no
    height-for-width of its own: there Qt would get ``-1`` back and collapse
    the widget to nothing.

    Call this after the children are in place; it is cheap and idempotent.
    """
    layout = widget.layout()
    wanted = layout is not None and layout.hasHeightForWidth()
    policy = widget.sizePolicy()
    if policy.hasHeightForWidth() != wanted:
        policy.setHeightForWidth(wanted)
        widget.setSizePolicy(policy)
        widget.updateGeometry()
    return wanted
