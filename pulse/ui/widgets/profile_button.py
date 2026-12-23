"""The header's profile control: who this installation belongs to."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy, QWidget

from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox


class Avatar(QFrame):
    """A circle showing the profile's initials, or a neutral glyph."""

    def __init__(
        self,
        theme: ThemeManager,
        *,
        diameter: int = 30,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._initials = ""
        self._diameter = diameter
        self.setFixedSize(QSize(diameter, diameter))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        theme.theme_changed.connect(self.update)

    def set_name(self, name: str) -> None:
        self._initials = _initials(name)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt naming
        colors = self._theme.colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.accent_soft if self._initials else colors.surface_raised))
        painter.drawEllipse(self.rect().adjusted(0, 0, -1, -1))

        if self._initials:
            font = QFont(self._theme.font_family)
            font.setPixelSize(max(10, round(self._diameter * 0.40)))
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(colors.accent))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._initials)
        else:
            glyph = self._theme.pixmap("user", "muted", round(self._diameter * 0.52))
            size = glyph.size() / glyph.devicePixelRatio()
            painter.drawPixmap(
                round((self.width() - size.width()) / 2),
                round((self.height() - size.height()) / 2),
                glyph,
            )
        painter.end()


class ProfileButton(QPushButton):
    """Shows whose copy of Pulse this is, and opens Settings when clicked.

    The name here is the local profile, not an account. An account is
    optional, off until the student turns it on, and lives on the Settings
    page; this control says "on this device" because that is where the
    records are whether or not one has been added.
    """

    #: Asks the shell to open a page.
    page_requested = Signal(str)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("ProfileButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip("Open Settings")

        layout = hbox(self, margins=(4, 3, 10, 3), spacing=9)
        self._avatar = Avatar(theme, parent=self)
        layout.addWidget(self._avatar)

        self._text = QWidget(self)
        text = vbox(self._text, spacing=0)
        self._name = styled_label("", "ProfileName", parent=self)
        self._role = styled_label("On this device", "ProfileRole", parent=self)
        text.addWidget(self._name)
        text.addWidget(self._role)
        layout.addWidget(self._text)

        self.clicked.connect(lambda: self.page_requested.emit("settings"))
        self.set_profile("")

    # ``QPushButton`` sizes itself from its own text and icon and ignores any
    # child layout, so a button built out of widgets would collapse onto
    # itself. Both hints are delegated to the layout instead.
    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        layout = self.layout()
        return layout.minimumSize() if layout is not None else super().minimumSizeHint()

    def set_compact(self, compact: bool) -> None:
        """Avatar only, with the name moved into the tooltip."""
        self._text.setVisible(not compact)
        self.setToolTip(
            f"{self._name.text()} - on this device. Open Settings"
            if compact
            else "Open Settings"
        )

    def set_profile(self, display_name: str) -> None:
        """Show ``display_name``, or invite the student to add one."""
        name = display_name.strip()
        self._avatar.set_name(name)
        self._name.setText(name or "Add your name")
        self._role.setText("On this device" if name else "Open Settings")
        self.setToolTip(f"{name} - open Settings" if name else "Add your name in Settings")


def _initials(name: str) -> str:
    """Up to two initials from a display name."""
    parts = [part for part in name.replace("-", " ").split() if part]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()
