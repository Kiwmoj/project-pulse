"""Every dialog, opened for real.

These are the audit made permanent: each dialog has to open, carry a way to
cancel and a way to submit, refuse an empty form with a message rather than
writing nothing in silence, and fit on a laptop screen - with its footer
still reachable when the form is taller than the screen is.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QPushButton, QScrollArea

from pulse.data.context import DataContext
from pulse.data.models import Quest, Workout
from pulse.services.settings_service import SettingsService
from pulse.services.training_service import TrainingService
from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.catalogue_dialog import CatalogueDialog
from pulse.ui.dialogs.exam_dialog import ExamDialog
from pulse.ui.dialogs.exercise_dialog import ExerciseDialog
from pulse.ui.dialogs.journal_dialog import JournalDialog
from pulse.ui.dialogs.plan_dialog import PlanDialog
from pulse.ui.dialogs.quest_dialog import QuestDialog, QuestStepDialog
from pulse.ui.dialogs.schedule_dialog import ScheduleDialog
from pulse.ui.dialogs.session_dialog import SessionDialog
from pulse.ui.theme.theme_manager import ThemeManager


@pytest.fixture
def theme(qt_app, settings: SettingsService) -> ThemeManager:
    manager = ThemeManager(qt_app, settings)
    manager.apply()
    yield manager
    manager.setParent(None)
    manager.deleteLater()


def _plan(context: DataContext):
    workout = context.workouts.add(
        Workout(name="Lower body", focus="strength", planned_minutes=45)
    )
    return TrainingService(context).plan(workout.id or 0)


def _every_dialog(theme: ThemeManager, context: DataContext) -> dict[str, PulseDialog]:
    quest = context.quests.add(Quest(title="Three walks"))
    return {
        "activity": ActivityDialog(theme),
        "catalogue": CatalogueDialog(theme),
        "exam": ExamDialog(theme, subjects=("Maths",)),
        "exercise": ExerciseDialog(theme),
        "journal": JournalDialog(theme, known_tags=("easy",)),
        "plan": PlanDialog(theme),
        "quest": QuestDialog(theme),
        "quest step": QuestStepDialog(theme, quest=quest),
        "schedule": ScheduleDialog(theme),
        "session": SessionDialog(theme, plan=_plan(context)),
    }


def _buttons(dialog: PulseDialog) -> list[str]:
    return [b.text() for b in dialog.findChildren(QPushButton) if b.text().strip()]


# ------------------------------------------------------------------ opening


def test_every_dialog_opens_with_a_way_out_and_a_way_on(
    theme: ThemeManager, context: DataContext, qt_app
) -> None:
    for name, dialog in _every_dialog(theme, context).items():
        dialog.show()
        qt_app.processEvents()
        labels = _buttons(dialog)
        assert "Cancel" in labels, name
        assert dialog._submit.text().strip(), name  # noqa: SLF001
        assert dialog._submit.isDefault(), name  # noqa: SLF001
        assert dialog.isModal(), name
        dialog.close()
        dialog.deleteLater()


def test_no_dialog_is_taller_than_the_screen_it_opens_on(
    theme: ThemeManager, context: DataContext, qt_app
) -> None:
    """A dialog that runs off the bottom takes its Save button with it."""
    screen = QGuiApplication.primaryScreen()
    assert screen is not None
    room = screen.availableGeometry().height()

    for name, dialog in _every_dialog(theme, context).items():
        dialog.show()
        qt_app.processEvents()
        assert dialog.sizeHint().height() <= room, name
        dialog.close()
        dialog.deleteLater()


def test_a_long_form_scrolls_rather_than_hiding_its_buttons(
    theme: ThemeManager, context: DataContext, qt_app
) -> None:
    dialog = ExamDialog(theme, subjects=("Maths",))
    dialog.show()
    qt_app.processEvents()
    # Sized after showing: the dialog settles its own size the first time it
    # is shown, which is what makes this worth testing at all.
    dialog.resize(dialog.width(), 320)
    qt_app.processEvents()

    scroll = dialog.findChild(QScrollArea)
    assert scroll is not None
    assert scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert dialog._submit.isVisible()  # noqa: SLF001
    bottom = dialog._submit.mapTo(dialog, dialog._submit.rect().bottomLeft()).y()  # noqa: SLF001
    assert bottom <= dialog.height()

    dialog.close()
    dialog.deleteLater()


def test_no_dialog_is_wider_than_a_small_window(
    theme: ThemeManager, context: DataContext, qt_app
) -> None:
    """1024 wide is the smallest window Pulse supports."""
    for name, dialog in _every_dialog(theme, context).items():
        dialog.show()
        qt_app.processEvents()
        assert dialog.sizeHint().width() <= 1024, name
        dialog.close()
        dialog.deleteLater()


# --------------------------------------------------------------- validation


def test_an_empty_form_is_refused_in_words_rather_than_in_silence(
    theme: ThemeManager, qt_app
) -> None:
    dialog = ActivityDialog(theme)
    dialog.show()
    qt_app.processEvents()

    dialog._try_accept()  # noqa: SLF001

    assert dialog.result() != ActivityDialog.DialogCode.Accepted
    assert dialog._message.isVisible()  # noqa: SLF001
    assert dialog._message.text()  # noqa: SLF001
    dialog.close()
    dialog.deleteLater()


def test_a_message_clears_once_it_no_longer_applies(
    theme: ThemeManager, qt_app
) -> None:
    dialog = ActivityDialog(theme)
    dialog.show()
    dialog.show_message("Something was wrong")

    dialog.clear_message()

    assert not dialog._message.isVisible()  # noqa: SLF001
    dialog.close()
    dialog.deleteLater()


def test_escape_closes_a_dialog_without_writing_anything(
    theme: ThemeManager, qt_app
) -> None:
    dialog = ActivityDialog(theme)
    dialog.show()
    qt_app.processEvents()

    dialog.reject()

    assert dialog.result() == ActivityDialog.DialogCode.Rejected
    dialog.deleteLater()


def test_a_dialog_that_is_filled_in_reports_what_was_entered(
    theme: ThemeManager, qt_app
) -> None:
    dialog = ActivityDialog(theme)
    dialog.show()
    dialog._title.setText("Evening run")  # noqa: SLF001
    dialog._duration.setValue(40)  # noqa: SLF001

    assert dialog.validate() == []
    recorded = dialog.result_activity()
    assert recorded.title == "Evening run"
    assert recorded.duration_minutes == 40
    dialog.close()
    dialog.deleteLater()
