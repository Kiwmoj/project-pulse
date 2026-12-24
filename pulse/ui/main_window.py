"""The PULSE main window.

The window owns the shell - frame, header, sidebar and page stack - and is the
only place that knows which page is current. Pages are built once from
:data:`pulse.ui.navigation.NAV_PAGES` and told when they become visible, so a
new module in a later phase is a new entry in that list plus a page class.
"""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QMainWindow, QMessageBox, QStackedWidget, QWidget

from pulse.config.constants import (
    APP_DISPLAY_NAME,
    DEFAULT_WINDOW_SIZE,
    MIN_WINDOW_SIZE,
    WIDE_LAYOUT_WIDTH,
    RESIZE_MARGIN,
)
from datetime import date

from pulse.core.datetime_utils import today
from pulse.core.logging_setup import get_logger
from pulse.services.account_service import describe_replaced
from pulse.services.registry import Services
from pulse.services.search_service import SearchResult
from pulse.ui.background import BackgroundWork
from pulse.ui.dialogs.shortcuts import ShortcutsDialog
from pulse.ui.navigation import NAV_PAGES, DEFAULT_PAGE_KEY, PageSpec, page_for_key
from pulse.ui.pages.base_page import BasePage
from pulse.ui.pages.achievements_page import AchievementsPage
from pulse.ui.pages.activity_page import ActivityPage
from pulse.ui.pages.command_center import CommandCenterPage
from pulse.ui.pages.module_page import ModulePage
from pulse.ui.pages.analytics_page import AnalyticsPage
from pulse.ui.pages.journal_page import JournalPage
from pulse.ui.pages.recovery_page import RecoveryPage
from pulse.ui.pages.schedule_page import SchedulePage
from pulse.ui.pages.settings_page import SettingsPage
from pulse.ui.pages.study_page import StudyPage
from pulse.ui.pages.training_page import TrainingPage
from pulse.ui.theme.icons import app_icon
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.frameless import ResizeFrame
from pulse.ui.widgets.notice_button import Notice
from pulse.ui.widgets.header_bar import HeaderBar
from pulse.ui.widgets.page_transition import PageFade
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.widgets.sidebar import Sidebar

logger = get_logger(__name__)

#: How often the header re-checks the date, so an app left open overnight
#: does not keep yesterday's heading.
_DATE_TICK_MS = 60_000


class MainWindow(QMainWindow):
    """Frameless shell: header, sidebar, page stack."""

    def __init__(
        self,
        theme: ThemeManager,
        services: Services,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._services = services
        self._settings = services.settings
        self._data = services.data
        self._dashboard = services.dashboard
        self._pages: dict[str, BasePage] = {}
        self._fades: dict[str, PageFade] = {}
        self._current_key = DEFAULT_PAGE_KEY
        # Started once the window is up, not here: building the window should
        # not be the thing that opens a socket.
        self._background: BackgroundWork | None = None
        self._last_date = today()
        #: Values a background sync replaced and nobody has been told about.
        #: Counted across syncs: two passes that replace one value each owe
        #: the student one notice saying two, not a notice that forgets the
        #: first. Cleared when the notice is opened.
        self._replaced_unread = 0

        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setWindowIcon(app_icon())
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setMinimumSize(*MIN_WINDOW_SIZE)

        self._build_shell()
        self._build_pages()
        self._install_shortcuts()
        self._restore_window_state()

        self.navigate(self._settings.start_page(), remember=False)
        self._refresh_profile()

        self._date_timer = QTimer(self)
        self._date_timer.setInterval(_DATE_TICK_MS)
        self._date_timer.timeout.connect(self._tick_date)
        self._date_timer.start()

        theme.theme_changed.connect(self._on_theme_changed)

    # ----------------------------------------------------------------- shell

    def _build_shell(self) -> None:
        self._frame = ResizeFrame(margin=RESIZE_MARGIN, parent=self)
        frame_layout = vbox(self._frame, margins=RESIZE_MARGIN, spacing=0)

        self._root = QFrame(self._frame)
        self._root.setObjectName("Root")
        root_layout = hbox(self._root, margins=0, spacing=0)

        self._sidebar = Sidebar(self._theme, parent=self._root)
        self._refresh_storage_note()
        self._sidebar.page_requested.connect(self.navigate)
        root_layout.addWidget(self._sidebar)

        content = QWidget(self._root)
        content.setObjectName("ContentArea")
        content_layout = vbox(content, margins=0, spacing=0)

        self._header = HeaderBar(self._theme, self._services.search, parent=content)
        self._header.minimise_requested.connect(self.showMinimized)
        self._header.maximise_toggled.connect(self.toggle_maximised)
        self._header.close_requested.connect(self.close)
        self._header.page_requested.connect(self.navigate)
        self._header.result_activated.connect(self._open_search_result)
        self._header.notice_activated.connect(self._open_notice)
        content_layout.addWidget(self._header)

        self._stack = QStackedWidget(content)
        self._stack.setObjectName("PageStack")
        content_layout.addWidget(self._stack, 1)

        root_layout.addWidget(content, 1)
        frame_layout.addWidget(self._root)
        self.setCentralWidget(self._frame)

    def _build_pages(self) -> None:
        """Build the page the window opens on, and nothing else yet.

        Every page reads the database and builds its widgets when it is
        created, so building all ten up front made start-up the sum of the
        whole application - several seconds once a student has a few years
        of records. Each page is now built the first time it is opened, so
        the window appears at once and the cost lands where the student
        asked for it.
        """
        self.page(NAV_PAGES[0].key)

    def page(self, key: str) -> BasePage:
        """The page for ``key``, building it the first time it is asked for."""
        existing = self._pages.get(key)
        if existing is not None:
            return existing
        spec = page_for_key(key)
        page = self._create_page(spec)
        page.navigate_requested.connect(self.navigate)
        self._pages[spec.key] = page
        self._fades[spec.key] = PageFade(page)
        self._stack.addWidget(page)
        logger.debug("Built the %s page", spec.key)
        return page

    def _create_page(self, spec: PageSpec) -> BasePage:
        if spec.key == "command_center":
            page = CommandCenterPage(spec, self._theme, self._services, parent=self)
            page.log_activity_requested.connect(self._record_activity)
            page.day_requested.connect(self._open_day)
            return page
        if spec.key == "activity":
            page = ActivityPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "schedule":
            page = SchedulePage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "training":
            page = TrainingPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "study":
            page = StudyPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "analytics":
            page = AnalyticsPage(spec, self._theme, self._services, parent=self)
            page.day_selected.connect(self._open_day)
            return page
        if spec.key == "journal":
            page = JournalPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "recovery":
            page = RecoveryPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "achievements":
            page = AchievementsPage(spec, self._theme, self._services, parent=self)
            page.data_changed.connect(self._on_records_changed)
            return page
        if spec.key == "settings":
            page = SettingsPage(
                spec,
                self._theme,
                self._settings,
                self._data,
                backups=self._services.backups,
                accounts=self._services.accounts,
                telemetry=self._services.telemetry,
                parent=self,
            )
            page.preferences_changed.connect(self._on_preferences_changed)
            page.account_changed.connect(self._refresh_storage_note)
            page.account_changed.connect(self._drop_notices_without_an_account)
            page.data_restored.connect(self._on_data_restored)
            page.profile_changed.connect(self._refresh_dashboard)
            page.profile_changed.connect(self._refresh_profile)
            return page
        return ModulePage(spec, self._theme, parent=self)

    def _install_shortcuts(self) -> None:
        """Ctrl+1..9 select a page, F5 reloads it, Ctrl+Q or Ctrl+W quits.

        Anything bound here needs a line in
        :mod:`pulse.ui.dialogs.shortcuts`, which is the only place a student
        can find out these keys exist.
        """
        for index, spec in enumerate(NAV_PAGES, start=1):
            if index > 9:
                break
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), self)
            shortcut.activated.connect(lambda key=spec.key: self.navigate(key))

        reload_shortcut = QShortcut(QKeySequence("F5"), self)
        reload_shortcut.activated.connect(self._reload_current_page)

        # Three ways out, because a frameless window hides the one Windows
        # usually provides: the X in the corner, the shortcut every desktop
        # application uses, and Alt+F4, which Qt handles for us.
        for sequence in ("Ctrl+Q", "Ctrl+W"):
            quit_shortcut = QShortcut(QKeySequence(sequence), self)
            quit_shortcut.activated.connect(self.close)

        search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        search_shortcut.activated.connect(self._header.focus_search)

        # F1 because a frameless window has no menu bar to hang Help from,
        # and F1 is the one key every desktop application agrees on.
        help_shortcut = QShortcut(QKeySequence("F1"), self)
        help_shortcut.activated.connect(self.show_shortcuts)

    def show_shortcuts(self) -> None:
        """Show the keyboard shortcut sheet."""
        ShortcutsDialog(self._theme, parent=self).exec()

    # ------------------------------------------------------------ navigation

    def _refresh_storage_note(self) -> None:
        """Keep the sidebar honest about where this student's records are."""
        accounts = getattr(self._services, "accounts", None)
        if accounts is None:
            return
        account = accounts.account()
        signed_in = bool(account and account.signed_in)
        self._sidebar.set_storage_note(
            signed_in=signed_in, email=account.email if signed_in else None
        )

    # ------------------------------------------------------------ background

    def start_background_work(self) -> None:
        """Begin syncing and sending reports on a timer.

        Called after the window is shown. Does nothing at all until this
        computer has been pointed at a PULSE server.
        """
        if self._background is not None:
            return
        self._background = BackgroundWork(self._services, parent=self)
        self._background.finished.connect(self._background_finished)
        self._background.start()

    @property
    def background(self) -> BackgroundWork | None:
        return self._background

    def _background_finished(self, outcome: object) -> None:
        # The sidebar says where the records are; a sync may have changed the
        # answer, and a page showing synced records may now be out of date.
        self._refresh_storage_note()
        report = getattr(outcome, "report", None)
        replaced = int(getattr(report, "replaced", 0) or 0)
        if replaced:
            # Nothing else would say so. This sync ran on a timer, the window
            # was showing something else, and the value it pushed out of the
            # way is on the server where the student has no reason to look.
            self._replaced_unread += replaced
            self._show_notices()
        if report is not None and report.total:
            # Records arrived or went. Whatever is on screen was drawn before
            # they did.
            self._reload_current_page()

    # ------------------------------------------------------------- notices

    def _notices(self) -> tuple[Notice, ...]:
        """Everything the header should be saying right now."""
        if not self._replaced_unread:
            return ()
        return (
            Notice(
                text=describe_replaced(self._replaced_unread, where=False),
                page="settings",
                key="replaced",
            ),
        )

    def _show_notices(self) -> None:
        self._header.set_notices(self._notices())

    def _drop_notices_without_an_account(self) -> None:
        """Signing out takes the notice with it.

        Reading a replaced value needs the account's token, and the values
        themselves are on the server. A notice left behind after signing out
        would lead to a dialog that could only come back empty.
        """
        accounts = getattr(self._services, "accounts", None)
        if accounts is None or not accounts.signed_in():
            self._replaced_unread = 0
            self._show_notices()

    def _open_notice(self, notice: object) -> None:
        """Take the student to the thing the notice is about, and stop saying it."""
        key = getattr(notice, "key", "")
        page_key = getattr(notice, "page", "")
        if key == "replaced":
            self._replaced_unread = 0
        self._show_notices()
        if page_key:
            self.navigate(page_key)
        if key == "replaced":
            page = self._pages.get("settings")
            card = getattr(page, "account_card", None)
            if card is not None:
                card.show_replaced_values()

    def navigate(self, page_key: str, *, remember: bool = True) -> None:
        """Show the page for ``page_key``, or the Command Center if unknown."""
        spec = page_for_key(page_key)
        page = self.page(spec.key)

        previous = self._pages.get(self._current_key)
        if previous is not None and previous is not page:
            previous.on_hide()

        changed = previous is not page
        self._current_key = spec.key
        self._stack.setCurrentWidget(page)
        self._sidebar.set_active(spec.key)
        self._header.set_page(spec)
        drawing = time.perf_counter()
        page.on_show()
        drew_in = int((time.perf_counter() - drawing) * 1000)
        if changed:
            self._fades[spec.key].play()
        if remember:
            logger.debug("Navigated to %s", spec.key)
        # How long a page takes to draw on a real history is the single most
        # useful number in the digest, and the one nobody reports by hand.
        # Dropped entirely unless the student has agreed to reporting.
        telemetry = getattr(self._services, "telemetry", None)
        if telemetry is not None and changed:
            telemetry.record("page_viewed", page=spec.key, draw_ms=drew_in)

    @property
    def current_page_key(self) -> str:
        return self._current_key

    def _reload_current_page(self) -> None:
        page = self._pages.get(self._current_key)
        if page is not None:
            page.on_show()

    def _record_activity(self, suggestion: object = None) -> None:
        """Open the activity form, from wherever it was asked for."""
        # Built on demand: the dashboard can ask for this before the feed
        # has ever been opened.
        page = self.page("activity")
        if isinstance(page, ActivityPage):
            page.open_record_dialog(suggestion)

    def _open_day(self, day: object) -> None:
        """Show one day in the activity feed (a chart bar was clicked)."""
        self.navigate("activity")
        page = self.page("activity")
        if isinstance(page, ActivityPage) and isinstance(day, date):
            page.show_day(day)

    def _on_records_changed(self) -> None:
        """A page wrote to the database: re-read anything that shows it.

        Starting a training plan records an activity, and recording an
        activity changes what a plan can report about its own use, so neither
        page may keep what it read before the write.
        """
        self._refresh_dashboard()
        for key in ("activity", "training"):
            page = self._pages.get(key)
            reload_page = getattr(page, "reload", None)
            if callable(reload_page):
                reload_page()

    def _open_search_result(self, result: object) -> None:
        """Open the page a search hit belongs to and point it at the record."""
        if not isinstance(result, SearchResult):  # pragma: no cover - signal payload
            return
        self.navigate(result.page_key)
        page = self._pages.get(result.page_key)
        reveal = getattr(page, "reveal_record", None)
        if callable(reveal) and result.record_id is not None:
            reveal(result.record_id)

    def _refresh_profile(self) -> None:
        profile = self._data.profiles.get_active()
        self._header.set_profile_name(profile.display_name if profile else "")

    def _refresh_dashboard(self) -> None:
        dashboard = self._pages.get("command_center")
        if isinstance(dashboard, CommandCenterPage):
            dashboard.refresh()

    def _on_data_restored(self) -> None:
        """Every record was replaced, so every page has to read again."""
        logger.info("Records were restored: re-reading every page")
        self._refresh_dashboard()
        for key, page in self._pages.items():
            if key == "settings":
                continue
            reload_page = getattr(page, "reload", None)
            if callable(reload_page):
                reload_page()

    def _on_preferences_changed(self) -> None:
        self._dashboard.week_start = self._settings.week_start()
        self._refresh_dashboard()

    def _on_theme_changed(self) -> None:
        """Re-polish widgets whose style depends on a dynamic property."""
        self._apply_maximised_property()

    def _tick_date(self) -> None:
        current = today()
        if current != self._last_date:
            self._last_date = current
            self._header.refresh_date()
            self._refresh_dashboard()
            logger.info("Date rolled over to %s", current)

    # --------------------------------------------------------- window chrome

    def toggle_maximised(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self._apply_maximised_property()

    def _apply_maximised_property(self) -> None:
        maximised = self.isMaximized()
        self._header.set_maximised(maximised)
        self._frame.set_resizing_enabled(not maximised)
        self._frame.layout().setContentsMargins(
            *((0, 0, 0, 0) if maximised else (RESIZE_MARGIN,) * 4)
        )
        for widget in (self._root, self._frame):
            widget.setProperty("maximised", "true" if maximised else "false")
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    # ------------------------------------------------------- state restoring

    def _restore_window_state(self) -> None:
        state = self._settings.window_state()
        width = int(state.get("width", DEFAULT_WINDOW_SIZE[0]) or DEFAULT_WINDOW_SIZE[0])
        height = int(state.get("height", DEFAULT_WINDOW_SIZE[1]) or DEFAULT_WINDOW_SIZE[1])
        width = max(width, MIN_WINDOW_SIZE[0])
        height = max(height, MIN_WINDOW_SIZE[1])

        x, y = state.get("x"), state.get("y")
        width, height = self.fit_to_screen(width, height, x, y)
        self.resize(width, height)

        if isinstance(x, int) and isinstance(y, int) and self._is_on_a_screen(x, y, width, height):
            self.move(self._nudge_onto_screen(x, y, width, height))
        else:
            self._centre_on_screen()

        if state.get("maximised"):
            self.showMaximized()
        self._apply_maximised_property()

    def fit_to_screen(
        self, width: int, height: int, x: object = None, y: object = None
    ) -> tuple[int, int]:
        """Shrink a window size until it fits the screen it will open on.

        Pulse draws its own title bar, so a window taller than the display
        takes its close button off the bottom of the screen with it - and a
        window you cannot close is not a small problem. Fitting the screen
        therefore beats every other rule here, including the minimum size:
        on a display smaller than that minimum the minimum is lowered to
        match, and the layout does what it can with what is left.
        """
        screen = self._screen_for(x, y)
        if screen is None:
            return width, height
        available = screen.availableGeometry()
        # A little room for the taskbar's shadow and for the window to be
        # grabbed and moved afterwards.
        room_width = max(320, available.width() - 16)
        room_height = max(240, available.height() - 16)

        width = min(width, room_width)
        height = min(height, room_height)
        if width < self.minimumWidth() or height < self.minimumHeight():
            self.setMinimumSize(
                min(self.minimumWidth(), width), min(self.minimumHeight(), height)
            )
        return width, height

    def _screen_for(self, x: object, y: object):
        """The screen a window at ``x, y`` would open on, or the primary one."""
        if isinstance(x, int) and isinstance(y, int):
            found = QGuiApplication.screenAt(QPoint(x, y))
            if found is not None:
                return found
        return QGuiApplication.primaryScreen()

    def _nudge_onto_screen(self, x: int, y: int, width: int, height: int) -> QPoint:
        """Pull a restored position back until the whole window is visible.

        Overlapping a screen is not the same as being usable on it: a window
        whose top edge sits above the desktop has its own title bar - and so
        its close button - out of reach.
        """
        screen = self._screen_for(x, y)
        if screen is None:
            return QPoint(x, y)
        available = screen.availableGeometry()
        x = min(max(x, available.left()), max(available.left(), available.right() - width))
        y = min(max(y, available.top()), max(available.top(), available.bottom() - height))
        return QPoint(x, y)

    @staticmethod
    def _is_on_a_screen(x: int, y: int, width: int, height: int) -> bool:
        """Guard against restoring onto a monitor that is no longer attached."""
        for screen in QGuiApplication.screens():
            available = screen.availableGeometry()
            if available.intersects(QRect(x, y, width, height)):
                return True
        return False

    def _centre_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:  # pragma: no cover - always present in practice
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    def _save_window_state(self) -> None:
        geometry = self.normalGeometry() if self.isMaximized() else self.geometry()
        try:
            self._settings.set_window_state(
                {
                    "x": geometry.x(),
                    "y": geometry.y(),
                    "width": geometry.width(),
                    "height": geometry.height(),
                    "maximised": self.isMaximized(),
                }
            )
        except Exception:  # pragma: no cover - never block shutdown on this
            logger.exception("Could not save the window position")

    # ------------------------------------------------------------ narrowing

    def resizeEvent(self, event) -> None:  # noqa: N802, ANN001 - Qt naming
        """Choose the layout the new width can carry.

        Below ``WIDE_LAYOUT_WIDTH`` the sidebar drops to a rail of icons,
        each of which keeps its label as a tooltip. The header narrows
        itself: it reads its own width, which is the width it actually has
        once the rail has taken its share.
        """
        super().resizeEvent(event)
        self._apply_layout_mode(event.size().width())

    def _apply_layout_mode(self, width: int) -> None:
        self._sidebar.set_compact(width < WIDE_LAYOUT_WIDTH)

    # -------------------------------------------------------------- shutdown

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt naming
        """Confirm if asked to, persist window state, then release the database."""
        if self._settings.confirm_exit():
            answer = QMessageBox.question(
                self,
                "Close Pulse",
                "Close Pulse now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        self._date_timer.stop()
        # A focus session still running is closed with the seconds it has
        # reached, so quitting records what happened rather than losing it.
        study = self._pages.get("study")
        if isinstance(study, StudyPage):
            study.shut_down()
        self._save_window_state()
        logger.info("Main window closing")
        super().closeEvent(event)
