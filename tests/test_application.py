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
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from pulse.data.context import DataContext
from pulse.data.demo_data import _ACTIVITY_PLAN, _SEED_WEEKS, _TIMETABLE
from pulse.data.migrations import TARGET_SCHEMA_VERSION
from pulse.data.models import Activity
from pulse.main import main
from pulse.services.backup_service import BackupService
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.pages.command_center import CommandCenterPage
from pulse.ui.pages.module_page import ModulePage
from pulse.ui.pages.settings import reporting as reporting_module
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


@pytest.fixture(autouse=True)
def safety_copies_stay_in_the_sandbox(tmp_path: Path, monkeypatch) -> None:
    """Write the copies a restore or a deletion makes under ``tmp_path``.

    These tests run against a database held in memory, which has no folder
    of its own, and a test must never write somebody's records into their
    real documents folder.
    """
    original = BackupService.write_safety_copy

    def _into_the_sandbox(self, folder: Path | None = None, **kwargs):
        return original(self, folder or tmp_path / "safety", **kwargs)

    monkeypatch.setattr(BackupService, "write_safety_copy", _into_the_sandbox)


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


def test_the_window_opens_on_one_page_and_builds_the_rest_when_asked(
    window: MainWindow,
) -> None:
    """Start-up builds the page it opens on; the others wait to be asked for.

    Building ten pages of a long history takes seconds, and a student only
    ever looks at one of them first.
    """
    assert set(window._pages) == {"command_center"}  # noqa: SLF001
    assert window.current_page_key == "command_center"
    # Small enough to fit a modest laptop display. Pulse draws its own
    # title bar, so a window that cannot fit the screen takes its close
    # button off the edge with it.
    assert window.minimumWidth() <= 880
    assert window.minimumHeight() <= 600

    for spec in NAV_PAGES:
        assert window.page(spec.key) is not None
    assert set(window._pages) == {page.key for page in NAV_PAGES}  # noqa: SLF001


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
        page = window.page(spec.key)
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
    """Find a named control on the Settings page, whichever card owns it.

    Settings is seven cards in seven modules, and which card a control sits on
    is the page's business rather than a test's. A test that wants the density
    combo should not have to know it belongs to appearance and not
    preferences, so this looks on the page and then on each of its cards.
    """
    if hasattr(page, attribute):
        return getattr(page, attribute)
    cards = (
        page.appearance_card,
        page.preferences_card,
        page.storage_card,
        page.account_card,
        page.reporting_card,
        page.data_card,
        page.about_card,
    )
    for card in cards:
        if card is not None and hasattr(card, attribute):
            return getattr(card, attribute)
    raise AttributeError(f"no card on the Settings page has {attribute}")


def test_the_appearance_card_states_the_look_rather_than_offering_one(window: MainWindow, settings: SettingsService) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    assert isinstance(page, SettingsPage)

    # One look, so no picker: a control offering a single choice is not a
    # setting. The page says what the look is instead.
    assert not page.findChildren(QComboBox, "ThemeCombo")
    assert not hasattr(page.appearance_card, "_theme_combo")

    words = "\n".join(label.text() for label in page.findChildren(QLabel))
    assert "lime" in words.lower()
    assert "never opens larger than the display" in words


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
    page.preferences_card._save_display_name()  # noqa: SLF001

    assert settings.display_name() == "Alex Carter"
    dashboard = window._pages["command_center"]  # noqa: SLF001
    assert isinstance(dashboard, CommandCenterPage)
    assert dashboard.snapshot is not None
    assert dashboard.snapshot.display_name == "Alex Carter"


def test_blank_display_name_is_reported_not_saved(window: MainWindow) -> None:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    _control(page, "_name_edit").setText("   ")
    page.preferences_card._save_display_name()  # noqa: SLF001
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
    assert page.storage_card._grid.count() > 0  # noqa: SLF001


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


# ------------------------------------------------------------- data control


def _settings_page(window: MainWindow) -> SettingsPage:
    window.navigate("settings")
    page = window._pages["settings"]  # noqa: SLF001
    assert isinstance(page, SettingsPage)
    return page


def _record(context: DataContext, title: str = "Evening run") -> Activity:
    return context.activities.add(
        Activity(
            title=title,
            activity_type="run",
            occurred_on=date(2026, 3, 11),
            duration_minutes=40,
        )
    )


def test_a_backup_is_written_where_the_student_chose(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    target = tmp_path / "my-backup.json"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)

    page.data_card.save_backup()  # noqa: SLF001

    assert target.exists()
    assert "Evening run" in target.read_text(encoding="utf-8")
    assert "Backup written to" in page.data_card._status.text()  # noqa: SLF001


def test_cancelling_the_backup_dialog_writes_nothing(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: ("", ""))

    page.data_card.save_backup()  # noqa: SLF001

    assert list(tmp_path.iterdir()) == []


def test_a_restore_asks_first_and_does_nothing_when_the_answer_is_no(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context, "In the backup")
    page = _settings_page(window)
    target = tmp_path / "backup.json"
    page._backups.write_backup(target)  # noqa: SLF001
    context.activities.delete(1)
    _record(context, "Added afterwards")

    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(target), "")
    )
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No
    )

    page.data_card.restore_backup()  # noqa: SLF001

    titles = [item.title for item in context.activities.list_recent(limit=5)]
    assert titles == ["Added afterwards"]
    assert page.data_card._status.text() == "Nothing was restored."  # noqa: SLF001


def test_a_restore_puts_the_records_back_and_tells_every_page(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context, "In the backup")
    page = _settings_page(window)
    target = tmp_path / "backup.json"
    page._backups.write_backup(target)  # noqa: SLF001
    context.activities.delete(1)

    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(target), "")
    )
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    heard: list[int] = []
    page.data_restored.connect(lambda: heard.append(1))

    page.data_card.restore_backup()  # noqa: SLF001

    titles = [item.title for item in context.activities.list_recent(limit=5)]
    assert titles == ["In the backup"]
    assert heard == [1]
    assert "restored" in page.data_card._status.text()  # noqa: SLF001
    dashboard = window._pages["command_center"]  # noqa: SLF001
    assert dashboard.snapshot is not None


def test_a_file_that_is_not_a_backup_is_refused_in_words(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    note = tmp_path / "notes.txt"
    note.write_text("not a backup", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(note), "")
    )
    warned: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda _self, _title, text, *a, **k: warned.append(text)
    )

    page.data_card.restore_backup()  # noqa: SLF001

    assert warned and "not a Pulse backup" in warned[0]
    assert context.activities.list_recent(limit=5)


def test_a_table_exports_as_csv_where_the_student_chose(
    window: MainWindow, context: DataContext, tmp_path: Path, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    page.data_card.fill_tables()  # noqa: SLF001
    index = page.data_card._table_combo.findData("activities")  # noqa: SLF001
    assert index >= 0
    page.data_card._table_combo.setCurrentIndex(index)  # noqa: SLF001
    target = tmp_path / "activities.csv"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )

    page.data_card.export_table()  # noqa: SLF001

    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("id,title,activity_type")
    assert "Evening run" in rows[1]
    assert "1 row written" in page.data_card._status.text()  # noqa: SLF001


def test_the_data_card_says_what_a_backup_is_before_anything_is_clicked(
    window: MainWindow,
) -> None:
    page = _settings_page(window)
    words = "\n".join(
        label.text() for label in page.findChildren(QLabel) if label.isVisibleTo(page)
    )

    assert "plain JSON file written where you choose" in words
    assert "never leaves this computer" in words


# ------------------------------------------------------- deleting your data


def test_deleting_records_asks_first_and_does_nothing_if_refused(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    monkeypatch.setattr(
        "pulse.ui.pages.settings.data.confirm", lambda *args, **kwargs: False
    )

    page.data_card.delete_data("records")  # noqa: SLF001

    assert context.db.row_count("activities") == 1
    assert "Nothing was deleted" in page.data_card._status.text()  # noqa: SLF001


def test_the_question_says_how_much_goes_and_how_to_get_it_back(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    asked: dict[str, str] = {}

    def _capture(theme, *, title: str, question: str, **kwargs) -> bool:
        asked["title"] = title
        asked["question"] = question
        return False

    monkeypatch.setattr("pulse.ui.pages.settings.data.confirm", _capture)
    page.data_card.delete_data("records")  # noqa: SLF001

    assert "record" in asked["question"]
    assert "backup of all of it is written first" in asked["question"]
    assert "Restore from a backup" in asked["question"]


def test_deleting_records_writes_a_copy_and_empties_the_pages(
    window: MainWindow, context: DataContext, monkeypatch
) -> None:
    _record(context)
    page = _settings_page(window)
    monkeypatch.setattr(
        "pulse.ui.pages.settings.data.confirm", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)

    page.data_card.delete_data("records")  # noqa: SLF001

    assert context.db.row_count("activities") == 0
    status = page.data_card._status.text()  # noqa: SLF001
    assert "Deleted" in status
    copy = Path(status.split("written to ")[1].rstrip("."))
    assert copy.is_file()
    assert "Evening run" in copy.read_text(encoding="utf-8")


def test_nothing_stored_means_nothing_to_delete(
    window: MainWindow, monkeypatch
) -> None:
    page = _settings_page(window)
    monkeypatch.setattr(
        "pulse.ui.pages.settings.data.confirm",
        lambda *args, **kwargs: pytest.fail("it must not ask about nothing"),
    )

    page.data_card.delete_data("records")  # noqa: SLF001

    assert "nothing stored to delete" in page.data_card._status.text()  # noqa: SLF001


def test_pulse_can_be_quit_from_the_keyboard(window: MainWindow) -> None:
    """A frameless window hides Windows' own close button, so Pulse offers
    the shortcut every desktop application uses - and one spare."""
    sequences = {
        shortcut.key().toString()
        for shortcut in window.findChildren(QShortcut)
    }
    assert "Ctrl+Q" in sequences
    assert "Ctrl+W" in sequences


def test_the_account_card_offers_the_values_syncing_replaced(
    window: MainWindow, monkeypatch
) -> None:
    """Signed out there is nothing to ask; signed in the button appears."""
    page = _settings_page(window)

    assert page.account_card._replaced_button.isHidden() is True  # noqa: SLF001

    # Pretend the student is signed in. The button's own job is to be
    # offered; what it fetches is covered in tests/test_account_service.py.
    monkeypatch.setattr(
        page._accounts,  # noqa: SLF001
        "summary",
        lambda: {
            "signed_in": True,
            "email": "sam@school.test",
            "server": "http://pulse.test",
            "waiting_to_send": 0,
            "last_sync_at": "2026-03-04 18:00",
        },
    )
    page.account_card.refresh()  # noqa: SLF001

    assert page.account_card._replaced_button.isHidden() is False  # noqa: SLF001
    assert page.account_card._replaced_button.text() == "Earlier versions kept on the server"  # noqa: SLF001


def test_every_key_pulse_listens_for_is_in_the_shortcut_sheet(
    window: MainWindow,
) -> None:
    """A shortcut sheet that has drifted is worse than none at all.

    The keys are bound in one place and written down in another, so nothing
    but a test stops somebody binding Ctrl+J and leaving the sheet claiming
    PULSE does not listen for it.
    """
    from pulse.ui.dialogs.shortcuts import GENERAL, page_shortcuts

    bound = {
        shortcut.key().toString()
        for shortcut in window.findChildren(QShortcut)
    }
    written = {keys for keys, _ in (*page_shortcuts(), *GENERAL)}

    # Alt+F4 is Windows', not ours: it is in the sheet because it works, and
    # it is not in `bound` because PULSE never binds it.
    missing = bound - written
    assert missing == set(), f"bound but not written down: {sorted(missing)}"


def test_the_shortcut_sheet_numbers_the_pages_the_sidebar_does(
    window: MainWindow,
) -> None:
    from pulse.ui.dialogs.shortcuts import page_shortcuts

    listed = page_shortcuts()
    assert listed[0] == ("Ctrl+1", NAV_PAGES[0].label)
    assert len(listed) == min(9, len(NAV_PAGES))
    for index, (keys, label) in enumerate(listed, start=1):
        assert keys == f"Ctrl+{index}"
        assert label == NAV_PAGES[index - 1].label


def test_f1_opens_the_shortcut_sheet(window: MainWindow, monkeypatch) -> None:
    import pulse.ui.main_window as main_window_module

    opened: list[str] = []

    class FakeSheet:
        def __init__(self, theme, *, parent=None) -> None:
            opened.append("built")

        def exec(self) -> int:
            opened.append("shown")
            return 0

    monkeypatch.setattr(main_window_module, "ShortcutsDialog", FakeSheet)
    window.show_shortcuts()
    assert opened == ["built", "shown"]

    bound = {
        shortcut.key().toString()
        for shortcut in window.findChildren(QShortcut)
    }
    assert "F1" in bound


def test_closing_the_window_asks_first_only_when_that_was_chosen(
    window: MainWindow, settings: SettingsService, monkeypatch
) -> None:
    asked: list[str] = []

    def _question(*args, **kwargs):
        asked.append("asked")
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", _question)

    settings.set_confirm_exit(False)
    window.close()
    assert asked == []
    assert window.isVisible() is False

    settings.set_confirm_exit(True)
    window.show()
    window.close()
    assert asked == ["asked"]
    assert window.isVisible() is False


def test_feedback_with_no_account_says_where_it_would_go(
    window: MainWindow, monkeypatch
) -> None:
    """A fresh install has no server, so "Send feedback" has no destination.

    Before the server address stopped defaulting to loopback, this opened the
    message box and posted what the student wrote to port 8000 of their own
    computer - whatever happened to be listening there.
    """
    page = _settings_page(window)
    opened = []
    monkeypatch.setattr(
        reporting_module, "FeedbackDialog", lambda *a, **k: opened.append(a)
    )

    page.reporting_card.open_feedback()  # noqa: SLF001

    assert opened == []
    assert "has no account" in page.reporting_card._status.text()  # noqa: SLF001


def test_erasing_reports_with_no_account_says_there_are_none(
    window: MainWindow,
) -> None:
    page = _settings_page(window)

    page.reporting_card.forget_reports()  # noqa: SLF001

    assert "no server holding anything" in page.reporting_card._status.text()  # noqa: SLF001


# ------------------------------------------- the cards stand on their own


def test_every_settings_card_builds_without_the_page(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    """The point of seven modules: no card needs the page, or the others.

    Settings was one 1,300-line class, so a card could quietly start reading
    another card's widgets and nothing would complain. Building each one with
    only the services it asks for is what stops that coming back - a card that
    reaches for a sibling cannot be constructed here.
    """
    from pulse.services.backup_service import BackupService
    from pulse.services.registry import Services
    from pulse.ui.pages.settings import (
        AboutCard,
        AccountCard,
        AppearanceCard,
        DataCard,
        PreferencesCard,
        ReportingCard,
        StorageCard,
    )
    from pulse.ui.theme.theme_manager import ThemeManager

    theme = ThemeManager(qt_app, settings)
    theme.apply()
    services = Services.build(context, settings)

    built = [
        AppearanceCard(theme),
        PreferencesCard(theme, settings),
        StorageCard(theme, context),
        AccountCard(theme, services.accounts),
        ReportingCard(theme, services.telemetry, accounts=services.accounts),
        DataCard(theme, BackupService(context)),
        AboutCard(theme),
    ]
    assert all(card is not None for card in built)
    for card in built:
        card.deleteLater()


def test_the_page_holds_every_card_it_builds(window: MainWindow) -> None:
    """Named attributes, so the shell and the tests do not grope for them."""
    page = _settings_page(window)
    assert page.appearance_card is not None
    assert page.preferences_card is not None
    assert page.storage_card is not None
    assert page.account_card is not None
    assert page.reporting_card is not None
    assert page.data_card is not None
    assert page.about_card is not None
