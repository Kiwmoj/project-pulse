"""The header's notice area: the few things PULSE has to say unprompted.

For most of this project there was nothing here, and the header said so: a
bell that can never ring is decoration. Syncing changed that. When two
computers edit the same record the later edit wins, the earlier value is kept
on the server, and until now nothing told the student it had happened - they
found out by opening Settings and looking, which is to say they did not find
out. A sync runs on a timer in the background, so the one moment they could
have been told passes with the window showing something else entirely.

So this is deliberately narrow. It appears only when there is something real
to say, carries the saying itself rather than a count of unread somethings,
and goes away when it has been read. Nothing queues here that the student
could have seen for themselves on the page they were already looking at.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.ui.theme.theme_manager import ThemeManager

#: How much of a notice goes in the tooltip before it is cut short. Long
#: enough for the sentences this raises; short enough that a tooltip does not
#: become a wall.
_TOOLTIP_LIMIT = 400


@dataclass(frozen=True, slots=True)
class Notice:
    """Something that happened which the student would not otherwise see."""

    text: str
    #: Which page acts on it, if any. Empty means there is nowhere to go and
    #: reading the notice is the whole of it.
    page: str = ""
    #: An identifier for the kind of notice, so one kind replaces itself
    #: instead of stacking up every time a sync runs.
    key: str = ""


class NoticeButton(QPushButton):
    """Shows that something needs saying - and nothing at all when it does not.

    Hidden while :meth:`set_notices` has nothing to show, which is almost
    always. The count appears only past the first, because "1" next to a
    single notice is noise.
    """

    #: The student asked to act on the notices. Carries the first
    #: :class:`Notice`, which is the one the tooltip led with.
    activated = Signal(object)

    def __init__(self, theme: ThemeManager, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._notices: tuple[Notice, ...] = ()
        self.setObjectName("NoticeButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setIconSize(QSize(16, 16))
        self.setVisible(False)
        self._apply_icon()
        theme.theme_changed.connect(self._apply_icon)
        self.clicked.connect(self._activate)

    def _apply_icon(self) -> None:
        self.setIcon(self._theme.icon("alert", "warning", 16))

    # ----------------------------------------------------------------- state

    @property
    def notices(self) -> tuple[Notice, ...]:
        return self._notices

    def set_notices(self, notices: tuple[Notice, ...] | list[Notice]) -> None:
        """Show exactly these, or disappear if there are none."""
        self._notices = tuple(notices)
        if not self._notices:
            self.setText("")
            self.setToolTip("")
            self.setAccessibleName("")
            self.setVisible(False)
            return

        count = len(self._notices)
        self.setText(str(count) if count > 1 else "")
        said = "\n\n".join(notice.text for notice in self._notices)
        if len(said) > _TOOLTIP_LIMIT:
            said = said[: _TOOLTIP_LIMIT - 1].rstrip() + "…"
        leads_somewhere = any(notice.page for notice in self._notices)
        self.setToolTip(said + ("\n\nClick to see." if leads_somewhere else ""))
        self.setAccessibleName(
            f"{count} notices" if count > 1 else "1 notice"
        )
        self.setVisible(True)

    def clear(self) -> None:
        self.set_notices(())

    def _activate(self) -> None:
        if self._notices:
            self.activated.emit(self._notices[0])
