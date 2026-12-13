"""End-to-end interface tests.

These run against a real Qt widget tree on the offscreen platform: the window
is built, navigated and driven exactly as the application does it.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton

from pulse.data.context import DataContext
from pulse.data.demo_data import _ACTIVITY_PLAN, _SEED_WEEKS, _TIMETABLE
from pulse.data.migrations import TARGET_SCHEMA_VERSION
from pulse.data.models import Activity
from pulse.main import main
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.pages.command_center import CommandCenterPage
from pulse.ui.pages.module_page import ModulePage
from pulse.ui.pages.settings_page import SettingsPage
from pulse.ui.theme.theme_manager import ThemeManager


def _destroy(window: MainWindow, qt_app) -> None:
    """Tear a window down for real.

    ``processEvents`` does not deliver ``DeferredDelete``, so without the
    explicit ``sendPostedEvents`` every window built by a test would stay
    alive and each later ``setStyleSheet`` would re-polish all of them.
    """
    theme = window._theme  # noqa: SLF001
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


@pytest.fixture
def window(
    qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(context, settings))
    yield main_window
    _destroy(main_window, qt_app)


# ------------------------------------------------------------------- the shell


def test_window_builds_every_page(window: MainWindow) -> None:
    assert set(window._pages) == {page.key for page in NAV_PAGES}  # noqa: SLF001
    assert window.current_page_key == "command_center"
    assert window.minimumWidth() >= 1024


def test_navigation_updates_the_shell(window: MainWindow) -> None:
    for spec in NAV_PAGES:
        window.navigate(spec.key)
        assert window.current_page_key == spec.key
        assert window._header._title.text() == spec.title  # noqa: SLF001
        button = window._sidebar.button_for(spec.key)  # noqa: SLF001
        assert button is not None and button.isChecked()


def test_unknown_page_key_is_safe(window: MainWindow) -> None:
    window.navigate("not-a-page")
    assert window.current_page_key == "command_center"


def test_start_page_preference_is_honoured(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    settings.set_start_page("analytics")
    theme = ThemeManager(qt_app, settings)
    window = MainWindow(theme, Services.build(context, settings))
    try:
        assert window.current_page_key == "analytics"
    finally:
        _destroy(window, qt_app)


def test_quick_actions_navigate(window: MainWindow) -> None:
    page = window._pages["command_center"]  # noqa: SLF001
    quick = [b for b in page.findChildren(QPushButton) if b.objectName() == "QuickAction"]
    assert quick, "the dashboard should offer quick navigation"
    quick[0].click()
    assert window.current_page_key != "command_center"


def test_window_state_is_saved_on_close(window: MainWindow, settings: SettingsService) -> None:
    window.resize(1200, 820)
    window.close()
    state = settings.window_state()
    assert state["width"] == 1200
    assert state["height"] == 820
    assert state["maximised"] is False


# ------------------------------------------------------------- command center


def test_dashboard_shows_empty_states_on_a_fresh_install(window: MainWindow) -> None:
    page = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(page, CommandCenterPage)
    assert page.snapshot is not None and page.snapshot.is_first_run

    from pulse.ui.widgets.empty_state import EmptyState

    assert page.findChildren(EmptyState), "an empty database must explain itself"


def test_dashboard_picks_up_new_records(window: MainWindow, context: DataContext) -> None:
    page = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(page, CommandCenterPage)

    context.activities.add(
        Activity(title="Evening run", occurred_on=date.today(), duration_minutes=40)
    )
    page.on_show()

    assert page.snapshot is not None
    assert not page.snapshot.is_first_run
    assert page.snapshot.overview.active_minutes == 40


# --------------------------------------------------------------- module pages


def test_module_pages_offer_only_a_real_action(window: MainWindow) -> None:
    for spec in NAV_PAGES:
        page = window._pages[spec.key]  # noqa: SLF001
        if not isinstance(page, ModulePage):
            continue
        buttons = page.findChildren(QPushButton)
        assert len(buttons) == 1, f"{spec.key} must not show placeholder controls"
        assert buttons[0].isEnabled()

        window.navigate(spec.key)
        buttons[0].click()
        assert window.current_page_key == "command_center"


# ------------------------------------------------------------------- settings


def _control(page: SettingsPage, attribute: str):
    return getattr(page, attribute)


def test_theme_selection_persists(window: MainWindow, settings: SettingsService) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    assert isinstance(page, SettingsPage)

    combo: QComboBox = _control(page, "_theme_combo")
    index = combo.findData("daylight")
    assert index >= 0
    combo.setCurrentIndex(index)

    assert settings.theme_key() == "daylight"
    assert window._theme.theme.key == "daylight"  # noqa: SLF001


def test_density_selection_persists(window: MainWindow, settings: SettingsService) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    combo: QComboBox = _control(page, "_density_combo")
    combo.setCurrentIndex(combo.findData("compact"))
    assert settings.density() == "compact"


def test_display_name_is_saved_and_reaches_the_dashboard(
    window: MainWindow, settings: SettingsService
) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    assert isinstance(page, SettingsPage)

    edit: QLineEdit = _control(page, "_name_edit")
    edit.setText("Alex Carter")
    page._save_display_name()  # noqa: SLF001

    assert settings.display_name() == "Alex Carter"
    dashboard = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(dashboard, CommandCenterPage)
    assert dashboard.snapshot is not None
    assert dashboard.snapshot.display_name == "Alex Carter"


def test_blank_display_name_is_reported_not_saved(window: MainWindow) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    _control(page, "_name_edit").setText("   ")
    page._save_display_name()  # noqa: SLF001
    assert _control(page, "_name_status").text()


def test_week_start_change_reaches_the_dashboard(window: MainWindow) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    combo: QComboBox = _control(page, "_week_start_combo")
    combo.setCurrentIndex(combo.findData(6))

    assert window._dashboard.week_start == 6  # noqa: SLF001
    dashboard = window._pages["command_center"]  # noqa: SLF001
    assert dashboard.snapshot is not None
    assert dashboard.snapshot.week.bars[0].label == "Sun"


def test_settings_reports_database_facts(window: MainWindow, context: DataContext) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    info = context.describe()
    assert info.schema_version == info.target_schema_version
    assert page._storage_grid.count() > 0  # noqa: SLF001


# ------------------------------------------------------------ bootstrap paths


def test_check_command_succeeds(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--check", "--data-dir", str(data_dir), "--log-level", "ERROR"]) == 0
    output = capsys.readouterr().out
    assert f"schema version : {TARGET_SCHEMA_VERSION}" in output
    assert "integrity      : ok" in output
    assert (data_dir / "pulse.db").is_file()


def test_seed_demo_populates_then_stays_idempotent(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--seed-demo", "--data-dir", str(data_dir), "--log-level", "ERROR"]
    assert main(arguments) == 0
    assert main(arguments) == 0
    capsys.readouterr()

    with DataContext.open(data_dir / "pulse.db") as data:
        assert data.schedule.count() == len(_TIMETABLE)
        assert data.activities.count() == len(_ACTIVITY_PLAN) * _SEED_WEEKS


# ------------------------------------------- school and well-being section


def _dashboard_text(page: CommandCenterPage) -> str:
    from PySide6.QtWidgets import QLabel

    return "\n".join(
        label.text() for label in page.findChildren(QLabel) if label.isVisibleTo(page)
    )


def test_the_dashboard_reads_study_exams_and_the_check_in_from_the_database(
    window: MainWindow, context: DataContext
) -> None:
    from pulse.data.models import Assessment, CheckIn, FocusSession

    day = date.today()
    context.focus.start(
        FocusSession(
            occurred_on=day,
            started_at=f"{day.isoformat()}T16:00:00",
            planned_minutes=50,
            focus_seconds=50 * 60,
            subject="Physics",
            status="finished",
        )
    )
    context.assessments.add(
        Assessment(title="Physics paper 2", kind="exam", due_on=day + timedelta(days=2))
    )
    context.checkins.save(CheckIn(entry_date=day, energy=4, sleep_quality=4, soreness=2))

    page = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(page, CommandCenterPage)
    page.on_show()

    words = _dashboard_text(page)
    assert "50 min across 1 session" in words
    assert "Physics paper 2 - in 2 days" in words
    assert "energy good, sleep well, soreness a little" in words


def test_the_dashboard_invites_a_check_in_when_there_is_none(
    window: MainWindow,
) -> None:
    from PySide6.QtWidgets import QPushButton

    page = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(page, CommandCenterPage)

    assert "Not answered yet today" in _dashboard_text(page)
    assert [
        button
        for button in page.findChildren(QPushButton)
        if button.text() == "Check in" and button.isVisibleTo(page)
    ]


def test_a_heavy_check_in_makes_the_dashboard_offer_rest_and_nothing_else(
    window: MainWindow, context: DataContext
) -> None:
    """The one place the two halves meet: what was said, and what follows."""
    from pulse.data.models import Activity as ActivityModel, CheckIn
    from pulse.ui.widgets.suggestion_card import SuggestionCard

    day = date.today()
    context.activities.add(
        ActivityModel(
            title="Long run",
            activity_type="run",
            occurred_on=day - timedelta(days=2),
            duration_minutes=60,
        )
    )
    context.checkins.save(CheckIn(entry_date=day, energy=1, soreness=5))

    page = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(page, CommandCenterPage)
    page.on_show()

    cards = page.findChildren(SuggestionCard)
    assert len(cards) == 1
    assert cards[0].suggestion.rule == "recovery_checkin"
    words = _dashboard_text(page)
    assert "Rest" in words
    assert "You said today is a heavy one" in words
