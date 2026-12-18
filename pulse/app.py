"""Application bootstrap.

Start-up order matters and is deliberate:

1. configure logging, so anything that fails afterwards is recorded;
2. create the Qt application, so a failure can be reported in a dialog;
3. open the database and migrate it;
4. build services, apply the theme, show the window.

A failure in step 3 is reported to the user and exits non-zero rather than
leaving a half-built window on screen.
"""

from __future__ import annotations

import time

import sys
from pathlib import Path
from typing import Sequence

from PySide6.QtWidgets import QApplication, QMessageBox

from pulse.config.app_config import AppConfig, load_config
from pulse.config.constants import APP_DISPLAY_NAME, APP_NAME, APP_ORGANISATION, APP_VERSION
from pulse.core.errors import PulseError
from pulse.core.logging_setup import configure_logging, get_logger, install_excepthook
from pulse.data.context import DataContext
from pulse.data.library import ensure_library
from pulse.services.dashboard_service import DashboardService
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.theme.icons import app_icon
from pulse.ui.theme.theme_manager import ThemeManager

logger = get_logger(__name__)


class PulseApplication:
    """Owns the process-wide objects and the start-up/shutdown sequence."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_config()
        self.qt_app: QApplication | None = None
        self.data: DataContext | None = None
        self.settings: SettingsService | None = None
        self.dashboard: DashboardService | None = None
        self.services: Services | None = None
        self.theme: ThemeManager | None = None
        self._started_at: float | None = None
        self.window: MainWindow | None = None

    # ------------------------------------------------------------- start-up

    def configure_logging(self) -> None:
        self.config.ensure_dirs()
        configure_logging(
            self.config.log_path,
            level=self.config.log_level,
            to_console=self.config.log_to_console,
            force=True,
        )
        logger.info(
            "%s %s starting (data: %s)", APP_DISPLAY_NAME, APP_VERSION, self.config.data_dir
        )

    def create_qt_application(self, argv: Sequence[str] | None = None) -> QApplication:
        existing = QApplication.instance()
        if isinstance(existing, QApplication):
            self.qt_app = existing
        else:
            self.qt_app = QApplication(list(argv or sys.argv))
        self.qt_app.setApplicationName(APP_NAME)
        self.qt_app.setApplicationDisplayName(APP_DISPLAY_NAME)
        self.qt_app.setApplicationVersion(APP_VERSION)
        self.qt_app.setOrganizationName(APP_ORGANISATION)
        # Fusion gives every platform the same widget metrics, so the design
        # system's spacing is the only thing deciding layout.
        self.qt_app.setStyle("Fusion")
        self.qt_app.setWindowIcon(app_icon())
        return self.qt_app

    def open_database(self) -> DataContext:
        """Open and migrate the database. Raises :class:`PulseError` on failure."""
        self.data = DataContext.from_config(self.config)
        logger.info(
            "Database ready at schema v%s (%s)",
            self.data.db.schema_version,
            self.config.database_path,
        )
        # A first start meets a library rather than two empty pages. An
        # established one is left exactly as the student has made it.
        installed = ensure_library(self.data)
        if installed is not None:
            logger.info("Starter library: %s", installed.summary)
        return self.data

    def build(self) -> MainWindow:
        """Create services, apply the design system and build the window."""
        if self.data is None:
            raise PulseError("The database must be opened before building the interface.")
        app = self.qt_app
        if app is None:
            raise PulseError("The Qt application must be created before the interface.")

        self.settings = SettingsService(self.data)
        self.services = Services.build(self.data, self.settings)
        self.dashboard = self.services.dashboard
        self.theme = ThemeManager(app, self.settings)
        self.theme.apply()

        self.window = MainWindow(self.theme, self.services)
        return self.window

    # ------------------------------------------------------------------- run

    def run(self, argv: Sequence[str] | None = None) -> int:
        """Full start-up, event loop, and ordered shutdown."""
        started_at = time.perf_counter()
        self._started_at = started_at
        self.configure_logging()
        app = self.create_qt_application(argv)
        install_excepthook(self._report_unexpected_error)

        try:
            self.open_database()
        except PulseError as exc:
            logger.critical("Start-up failed: %s", exc)
            self._show_startup_error(exc)
            return 1

        try:
            window = self.build()
        except PulseError as exc:
            logger.critical("Could not build the interface: %s", exc)
            self._show_startup_error(exc)
            self.shutdown()
            return 1

        window.show()
        logger.info("Interface ready")
        # After the window is up, never before it: a notice shown over a blank
        # screen is a notice nobody reads.
        self._offer_an_account(window)
        self._ask_about_reporting(window)
        self._report_start(started_at)
        # After the notice, so a student who has just declined is not synced
        # or reported on by a timer that was already running.
        window.start_background_work()
        try:
            exit_code = app.exec()
        finally:
            self.shutdown()
        logger.info("%s exited with code %s", APP_DISPLAY_NAME, exit_code)
        return int(exit_code)


    # -------------------------------------------------------------- account

    def _offer_an_account(self, window) -> None:
        """Offer an account once, on the first start, and never again.

        Not a gate. PULSE is complete without one, so the third button means
        it and the application carries on regardless of which is pressed - or
        of the dialog failing to open at all, which must never be the thing
        that stops somebody using their own records.
        """
        services = getattr(self, "services", None)
        if services is None or self.settings is None:
            return
        if self.settings.account_offered() or services.accounts.signed_in():
            return
        try:
            from pulse.ui.dialogs.account_dialog import CREATE, SIGN_IN, AccountDialog
            from pulse.ui.dialogs.welcome_dialog import WelcomeDialog
            from pulse.ui.dialogs.welcome_dialog import CREATE as WANT_CREATE
            from pulse.ui.dialogs.welcome_dialog import SIGN_IN as WANT_SIGN_IN

            welcome = WelcomeDialog(self.theme, parent=window)
            welcome.exec()
            # Recorded whatever they chose, including closing it: they have
            # been asked, and being asked again every launch is not an offer,
            # it is nagging.
            self.settings.set_account_offered()
            logger.info("Account offered at start-up; chose %s", welcome.choice)

            if welcome.choice in (WANT_CREATE, WANT_SIGN_IN):
                mode = CREATE if welcome.choice == WANT_CREATE else SIGN_IN
                dialog = AccountDialog(
                    self.theme, services.accounts, mode=mode, parent=window
                )
                if dialog.exec():
                    logger.info("Signed in at start-up")
                    window._refresh_storage_note()  # noqa: SLF001
        except Exception:  # noqa: BLE001 - never let this stop the application
            logger.exception("Could not offer an account at start-up")

    # -------------------------------------------------------- usage reports

    def _ask_about_reporting(self, window) -> None:
        """Show the reporting notice once, on the first start that can.

        Reporting stays off until this has been answered, so there is no window
        in which PULSE is collecting because the dialog has not appeared yet.
        A student who closes it without choosing is asked again next time,
        which is the right way round: silence is not consent.
        """
        services = getattr(self, "services", None)
        if services is None or services.telemetry.notice_seen():
            return
        try:
            from pulse.ui.dialogs.reporting_notice import ReportingNotice

            dialog = ReportingNotice(self.theme, parent=window)
            if dialog.exec():
                services.telemetry.record_notice_shown(enabled=dialog.enabled)
                logger.info(
                    "Usage reporting %s by the student",
                    "allowed" if dialog.enabled else "declined",
                )
        except Exception:  # noqa: BLE001 - a notice must never stop the app
            logger.exception("Could not show the usage-reporting notice")

    def _report_start(self, started_at: float) -> None:
        services = getattr(self, "services", None)
        if services is None:
            return
        services.telemetry.record(
            "app_started",
            cold_start_ms=int((time.perf_counter() - started_at) * 1000),
            schema_version=self.data.db.schema_version,
        )

    def _report_close(self) -> None:
        """A closing report. Stays queued and goes with the next start.

        Deliberately not flushed here. Quitting must not wait on a network,
        and the queue is a table rather than a list precisely so the last
        session's reports survive to the next one.
        """
        services = getattr(self, "services", None)
        if services is None or self.data is None:
            return
        try:
            if self._started_at is not None:
                services.telemetry.record(
                    "app_closed",
                    session_seconds=int(time.perf_counter() - self._started_at),
                    pages_visited=len(getattr(self.window, "_pages", ()) or ()),
                )
            counts = self.data.db
            services.telemetry.record(
                "record_counts",
                activities=counts.query_one("SELECT COUNT(*) AS n FROM activities")["n"],
                workouts=counts.query_one("SELECT COUNT(*) AS n FROM workouts")["n"],
                exercises=counts.query_one("SELECT COUNT(*) AS n FROM exercises")["n"],
                sets=counts.query_one("SELECT COUNT(*) AS n FROM exercise_sets")["n"],
                journal=counts.query_one("SELECT COUNT(*) AS n FROM journal_entries")["n"],
                checkins=counts.query_one("SELECT COUNT(*) AS n FROM checkins")["n"],
            )
        except Exception:  # noqa: BLE001 - never let a report stop a clean exit
            logger.debug("Could not record the closing report", exc_info=True)

    def shutdown(self) -> None:
        """Release the database. Safe to call more than once."""
        window = getattr(self, "window", None)
        if window is not None and getattr(window, "background", None) is not None:
            window.background.stop()
        self._report_close()
        if self.data is not None:
            self.data.close()
            self.data = None

    # ---------------------------------------------------------- error report

    def _show_startup_error(self, error: PulseError) -> None:
        detail = f"\n\nDetail: {error.detail}" if error.detail else ""
        location = f"\n\nLog file:\n{self.config.log_path}"
        # Telling a student only that it failed leaves them with nothing to
        # do. Their records are in one file and nothing here has deleted it,
        # so the two things that can actually help are named: where the file
        # is, and the backups folder a restore would read from.
        database = f"\n\nYour records are stored in:\n{self.config.database_path}"
        backups = Path(self.config.database_path).parent / "backups"
        recovery = (
            "\n\nNothing has been deleted. If this file is damaged, move it "
            "somewhere safe and start Pulse again to begin a new one, then "
            "use Settings - Your data - Restore from a backup."
        )
        if backups.exists():
            recovery += f"\n\nBackups Pulse has written are in:\n{backups}"
        if QApplication.instance() is None:  # pragma: no cover - no GUI available
            print(f"{error.message}{detail}{database}{recovery}", file=sys.stderr)
            return
        QMessageBox.critical(
            None,
            f"{APP_DISPLAY_NAME} could not start",
            f"{error.message}{detail}{database}{recovery}{location}",
        )

    def _report_unexpected_error(self, error: BaseException) -> None:
        """Tell the user an unexpected error was logged, without crashing out."""
        # The class of error and where it happened, never the message: an
        # exception's text routinely contains whatever value caused it, which
        # here could be something a student typed.
        services = getattr(self, "services", None)
        if services is not None:
            try:
                services.telemetry.record(
                    "error",
                    error_type=type(error).__name__,
                    where=getattr(self, "window", None)
                    and getattr(self.window, "current_page_key", "")
                    or "unknown",
                    handled=True,
                )
            except Exception:  # noqa: BLE001 - reporting must never add a fault
                logger.debug("Could not record the error report", exc_info=True)
        if QApplication.instance() is None:  # pragma: no cover
            return
        QMessageBox.critical(
            self.window,
            f"{APP_DISPLAY_NAME} hit an unexpected problem",
            "Something went wrong and has been written to the log file.\n\n"
            f"{type(error).__name__}: {error}\n\nLog file:\n{self.config.log_path}",
        )
