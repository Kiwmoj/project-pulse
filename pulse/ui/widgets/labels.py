"""Typography components.

Each helper returns a ``QLabel`` whose ``objectName`` matches a rule in the
generated stylesheet. Using them instead of raw labels is what keeps the type
hierarchy consistent across pages.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QLabel, QWidget


class WrappingLabel(QLabel):
    """A word-wrapped label that reserves the height its text actually needs.

    Qt offers height-for-width, but it only reaches a label if every layout
    between it and the window forwards it, and ``QGridLayout`` does not do so
    dependably: inside a reflowing card grid the label is handed the height of
    a single line while its text wraps onto three, and the rest is clipped.
    A *minimum* height, by contrast, is honoured by every layout and
    propagates all the way up, so the label measures its text at the width it
    was actually given and asks for that much room.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self._measured_width = -1

    def setText(self, text: str) -> None:  # noqa: N802 - Qt naming
        super().setText(text)
        self._measured_width = -1
        self._reserve_height(self.width())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._reserve_height(event.size().width())

    def _reserve_height(self, width: int) -> None:
        """Claim the height this text needs at ``width``, no more.

        ``QLabel.heightForWidth`` never reports less than the minimum height
        already set, so a reservation made while the label was narrow would
        latch: the label could grow but never shrink again, and a one-line
        sentence measured at 100px kept the five lines it needed there even
        once it had the full width. The minimum is therefore released before
        the text is measured.
        """
        if width <= 0 or width == self._measured_width:
            return
        self._measured_width = width
        reserved = self.minimumHeight()
        if reserved:
            self.setMinimumHeight(0)
        needed = self.heightForWidth(width)
        if needed <= 0:
            self.setMinimumHeight(reserved)
        elif needed != reserved:
            self.setMinimumHeight(needed)
        elif reserved:
            self.setMinimumHeight(reserved)


def styled_label(
    text: str,
    object_name: str,
    *,
    parent: QWidget | None = None,
    wrap: bool = False,
    alignment: Qt.AlignmentFlag | None = None,
    selectable: bool = False,
) -> QLabel:
    """Build a label bound to one design-system text style."""
    label = WrappingLabel(text, parent) if wrap else QLabel(text, parent)
    label.setObjectName(object_name)
    if alignment is not None:
        label.setAlignment(alignment)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def display(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "DisplayText", **kwargs)  # type: ignore[arg-type]


def title(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "TitleText", **kwargs)  # type: ignore[arg-type]


def heading(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "HeadingText", **kwargs)  # type: ignore[arg-type]


def subheading(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "SubheadingText", **kwargs)  # type: ignore[arg-type]


def body(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "BodyText", **kwargs)  # type: ignore[arg-type]


def secondary(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "SecondaryText", **kwargs)  # type: ignore[arg-type]


def muted(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "MutedText", **kwargs)  # type: ignore[arg-type]


def caption(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "CaptionText", **kwargs)  # type: ignore[arg-type]


def section_label(text: str, **kwargs: object) -> QLabel:
    """Small all-caps label that opens a group of controls or cards."""
    return styled_label(text.upper(), "SectionLabel", **kwargs)  # type: ignore[arg-type]


def metric_value(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "MetricValue", **kwargs)  # type: ignore[arg-type]


def metric_label(text: str, **kwargs: object) -> QLabel:
    return styled_label(text, "MetricLabel", **kwargs)  # type: ignore[arg-type]


def mono(text: str, **kwargs: object) -> QLabel:
    """Monospaced label, for paths and version numbers."""
    return styled_label(text, "MonoText", **kwargs)  # type: ignore[arg-type]


def badge(text: str, *, variant: str = "default", parent: QWidget | None = None) -> QLabel:
    """A small pill. ``variant`` is ``default``, ``accent`` or ``violet``."""
    names = {"default": "Badge", "accent": "BadgeAccent", "violet": "BadgeViolet"}
    label = QLabel(text, parent)
    label.setObjectName(names.get(variant, "Badge"))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label
