"""The Training page and its dialogs, driven as the user drives them.

Every assertion goes through the real widget tree on the offscreen platform: a
dialog is filled in and submitted, the records it produces are read back from
the database, and the page is re-read to prove it noticed.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel, QPushButton

from pulse.data.context import DataContext
from pulse.core.datetime_utils import today as today_date
from pulse.data.models import Activity, Exercise, ExerciseSet, Workout, WorkoutExercise
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.services.training_service import TrainingService
from pulse.ui.dialogs.activity_dialog import ActivityDialog
from pulse.ui.dialogs.catalogue_dialog import CatalogueDialog
from pulse.ui.dialogs.exercise_dialog import ExerciseDialog
from pulse.ui.dialogs.plan_dialog import PlanDialog
from pulse.ui.dialogs.session_dialog import SessionDialog
from pulse.ui.main_window import MainWindow
from pulse.ui.pages.training_page import TrainingPage
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.activity_row import ActivityRow
from pulse.ui.widgets.charts import ProgressionChart
from pulse.ui.widgets.empty_state import EmptyState
from pulse.ui.widgets.exercise_row import ExerciseRow
from pulse.ui.widgets.plan_card import PlanCard
from pulse.ui.widgets.rest_timer import RestTimer

TODAY = date(2026, 3, 11)


def _destroy(window: MainWindow, qt_app) -> None:
    theme = window._theme  # noqa: SLF001
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


def seed_plans(context: DataContext) -> DataContext:
    """Two plans with exercises and one without, as a student would build them."""
    service = TrainingService(context)
    service.save(
        Workout(
            name="Full body base",
            focus="strength",
            planned_minutes=45,
            notes="Squat, hinge, push, pull, carry.",
        ),
        [
            WorkoutExercise(
                name="Goblet squat", sets=3, reps="8-12", load_note="16 kg", rest_seconds=90
            ),
            WorkoutExercise(name="Press-up", sets=3, reps="to failure"),
            WorkoutExercise(name="Farmer carry", sets=3, reps="40 m", load_note="2 x 16 kg"),
        ],
    )
    service.save(
        Workout(name="Evening mobility", focus="mobility", planned_minutes=15),
        [WorkoutExercise(name="90/90 hip switch", sets=2, reps="8 each side")],
    )
    service.save(Workout(name="Easy aerobic", focus="cardio", planned_minutes=30))
    return context


@pytest.fixture
def trained(context: DataContext) -> DataContext:
    return seed_plans(context)


@pytest.fixture
def window(qt_app, trained: DataContext, settings: SettingsService) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(trained, settings))
    main_window.resize(1440, 900)
    yield main_window
    _destroy(main_window, qt_app)


@pytest.fixture
def theme(qt_app, settings: SettingsService) -> Iterator[ThemeManager]:
    manager = ThemeManager(qt_app, settings)
    manager.apply()
    yield manager
    manager.setParent(None)
    manager.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _training_page(window: MainWindow) -> TrainingPage:
    window.navigate("training")
    page = window._pages["training"]  # noqa: SLF001
    assert isinstance(page, TrainingPage)
    return page


def _text_of(widget) -> str:
    return " ".join(label.text() for label in widget.findChildren(QLabel))


def _plan_id(context: DataContext, name: str) -> int:
    plan = next(p for p in TrainingService(context).library().plans if p.name == name)
    assert plan.id is not None
    return plan.id


# ------------------------------------------------------------- the library


def test_the_page_renders_one_card_per_plan(window: MainWindow, trained: DataContext) -> None:
    page = _training_page(window)
    cards = page.findChildren(PlanCard)
    assert len(cards) == trained.workouts.count() == 3
    assert {card.plan.name for card in cards} == {
        "Full body base",
        "Evening mobility",
        "Easy aerobic",
    }


def test_a_card_lists_the_exercises_the_plan_holds(window: MainWindow) -> None:
    page = _training_page(window)
    card = next(c for c in page.findChildren(PlanCard) if c.plan.name == "Full body base")
    rows = card.findChildren(ExerciseRow)
    assert [row.exercise.name for row in rows] == [
        "Goblet squat",
        "Press-up",
        "Farmer carry",
    ]
    assert "3 x 8-12" in _text_of(rows[0])
    assert "16 kg" in _text_of(rows[0])


def test_a_plan_with_no_exercises_says_so_rather_than_showing_nothing(
    window: MainWindow,
) -> None:
    page = _training_page(window)
    card = next(c for c in page.findChildren(PlanCard) if c.plan.name == "Easy aerobic")
    assert not card.findChildren(ExerciseRow)
    assert "No exercises listed" in _text_of(card)


def test_filter_chips_narrow_the_rendered_list(window: MainWindow) -> None:
    page = _training_page(window)
    page._on_focus("mobility")  # noqa: SLF001
    assert [card.plan.name for card in page.findChildren(PlanCard)] == ["Evening mobility"]

    page._on_clear()  # noqa: SLF001
    assert len(page.findChildren(PlanCard)) == 3


def test_searching_narrows_the_list_to_what_matches(window: MainWindow) -> None:
    page = _training_page(window)
    page._on_search("goblet")  # noqa: SLF001
    assert [card.plan.name for card in page.findChildren(PlanCard)] == ["Full body base"]


def test_a_filter_that_matches_nothing_says_so_without_claiming_emptiness(
    window: MainWindow,
) -> None:
    page = _training_page(window)
    page._on_search("nothing matches this")  # noqa: SLF001

    assert not page.findChildren(PlanCard)
    states = page.findChildren(EmptyState)
    assert states, "an empty result must explain itself"
    assert "3 plans" in _text_of(states[0]), (
        "it must say the library is intact, not that no plan was ever built"
    )


def test_an_empty_library_explains_what_to_do(
    qt_app, context: DataContext, settings: SettingsService
) -> None:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(context, settings))
    page = _training_page(main_window)

    assert not page.findChildren(PlanCard)
    states = page.findChildren(EmptyState)
    assert states, "an empty library must say what to do"
    assert "No training plans yet" in _text_of(states[0])
    _destroy(main_window, qt_app)


def test_the_summary_shows_a_dash_rather_than_a_zero_before_anything_is_used(
    window: MainWindow,
) -> None:
    page = _training_page(window)
    assert page.library is not None
    assert page.library.used_count == 0
    summary = _text_of(page._summary_host)  # noqa: SLF001
    assert "Sessions recorded" in summary
    assert "Nothing recorded from a plan yet" in summary


# ---------------------------------------------------------- building a plan


def test_creating_a_plan_through_the_dialog_stores_it_with_its_exercises(
    window: MainWindow, trained: DataContext
) -> None:
    page = _training_page(window)
    before = trained.workouts.count()

    dialog = PlanDialog(window._theme, parent=window)  # noqa: SLF001
    dialog._name.setText("Hill repeats")  # noqa: SLF001
    dialog._focus.setCurrentIndex(dialog._focus.findData("cardio"))  # noqa: SLF001
    dialog._minutes.setValue(35)  # noqa: SLF001
    dialog._description.setPlainText("Six hard efforts up the long hill.")  # noqa: SLF001
    dialog._exercises.append(WorkoutExercise(name="Warm-up jog", reps="10 min"))  # noqa: SLF001
    dialog._exercises.append(  # noqa: SLF001
        WorkoutExercise(name="Hill effort", sets=6, reps="60 s", rest_seconds=120)
    )
    assert dialog.validate() == []

    page._save(dialog.result_workout(), dialog.result_exercises())  # noqa: SLF001
    dialog.deleteLater()

    assert trained.workouts.count() == before + 1
    stored = next(p for p in TrainingService(trained).library().plans if p.name == "Hill repeats")
    assert stored.planned_minutes == 35
    assert stored.focus == "cardio"
    assert stored.description == "Six hard efforts up the long hill."
    assert [e.name for e in stored.exercises] == ["Warm-up jog", "Hill effort"]
    assert "Hill repeats" in {card.plan.name for card in page.findChildren(PlanCard)}


def test_editing_a_plan_writes_the_change_and_redraws_the_card(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    plan_id = _plan_id(trained, "Evening mobility")

    opened: list[PlanDialog] = []

    def fill_and_accept(self: PlanDialog) -> int:
        opened.append(self)
        self._name.setText("Morning mobility")  # noqa: SLF001
        self._minutes.setValue(20)  # noqa: SLF001
        return 1

    monkeypatch.setattr(PlanDialog, "exec", fill_and_accept)
    page._edit(plan_id)  # noqa: SLF001

    assert opened, "editing must open the plan form"
    assert opened[0]._editing is not None  # noqa: SLF001
    reread = TrainingService(trained).plan(plan_id)
    assert reread is not None
    assert reread.name == "Morning mobility" and reread.planned_minutes == 20
    assert [e.name for e in reread.exercises] == ["90/90 hip switch"], (
        "the exercises it already had must survive an edit that did not touch them"
    )
    assert "Morning mobility" in {card.plan.name for card in page.findChildren(PlanCard)}


def test_the_plan_dialog_refuses_a_plan_with_no_name(theme: ThemeManager) -> None:
    dialog = PlanDialog(theme)
    dialog._name.setText("   ")  # noqa: SLF001
    problems = dialog.validate()
    assert problems and "name" in problems[0].lower()
    dialog.deleteLater()


def test_the_plan_dialog_returns_what_was_typed(theme: ThemeManager) -> None:
    dialog = PlanDialog(theme)
    dialog._name.setText("Core circuit")  # noqa: SLF001
    dialog._focus.setCurrentIndex(dialog._focus.findData("mobility"))  # noqa: SLF001
    dialog._minutes.setValue(12)  # noqa: SLF001

    workout = dialog.result_workout()
    assert workout.name == "Core circuit"
    assert workout.focus == "mobility"
    assert workout.planned_minutes == 12
    assert workout.notes is None, "a blank description is stored as nothing, not as ''"
    dialog.deleteLater()


def test_the_plan_dialog_says_what_starting_it_will_record(theme: ThemeManager) -> None:
    dialog = PlanDialog(theme)
    dialog._focus.setCurrentIndex(dialog._focus.findData("strength"))  # noqa: SLF001
    assert "strength" in _text_of(dialog._focus_field)  # noqa: SLF001

    dialog._focus.setCurrentIndex(dialog._focus.findData("cardio"))  # noqa: SLF001
    assert "cardio" in _text_of(dialog._focus_field)  # noqa: SLF001
    dialog.deleteLater()


def test_exercises_can_be_reordered_and_removed_in_the_dialog(theme: ThemeManager) -> None:
    plan_service_exercises = [
        WorkoutExercise(name="First"),
        WorkoutExercise(name="Second"),
        WorkoutExercise(name="Third"),
    ]
    dialog = PlanDialog(theme)
    dialog._exercises.extend(plan_service_exercises)  # noqa: SLF001
    dialog._render_exercises()  # noqa: SLF001

    dialog._move_exercise(2, -1)  # noqa: SLF001
    assert [e.name for e in dialog.exercises] == ["First", "Third", "Second"]

    dialog._move_exercise(0, -1)  # noqa: SLF001
    assert [e.name for e in dialog.exercises] == ["First", "Third", "Second"], (
        "the first exercise cannot move above itself"
    )

    dialog._remove_exercise(1)  # noqa: SLF001
    assert [e.name for e in dialog.exercises] == ["First", "Second"]
    assert [e.position for e in dialog.result_exercises()] == [0, 1]
    dialog.deleteLater()


def test_the_dialog_reorder_buttons_are_disabled_at_the_ends(theme: ThemeManager) -> None:
    dialog = PlanDialog(theme)
    dialog._exercises.extend(  # noqa: SLF001
        [WorkoutExercise(name="First"), WorkoutExercise(name="Second")]
    )
    dialog._render_exercises()  # noqa: SLF001

    rows = dialog.findChildren(ExerciseRow)
    assert len(rows) == 2
    first_buttons = rows[0].findChildren(QPushButton)
    last_buttons = rows[1].findChildren(QPushButton)
    # Move-up on the first row and move-down on the last have nothing to do.
    assert not first_buttons[0].isEnabled()
    assert first_buttons[1].isEnabled()
    assert last_buttons[0].isEnabled()
    assert not last_buttons[1].isEnabled()
    dialog.deleteLater()


def test_the_exercise_dialog_refuses_a_nameless_exercise(theme: ThemeManager) -> None:
    dialog = ExerciseDialog(theme)
    dialog._name.setText("  ")  # noqa: SLF001
    problems = dialog.validate()
    assert problems and "name" in problems[0].lower()
    dialog.deleteLater()


def test_the_exercise_dialog_leaves_blank_measurements_out(theme: ThemeManager) -> None:
    dialog = ExerciseDialog(theme)
    dialog._name.setText("Easy spin")  # noqa: SLF001
    assert dialog.validate() == []

    exercise = dialog.result_exercise()
    assert exercise.name == "Easy spin"
    assert exercise.sets is None
    assert exercise.reps is None
    assert exercise.load_note is None
    assert exercise.rest_seconds is None, "an untouched box is not a measured zero"
    dialog.deleteLater()


def test_the_exercise_dialog_round_trips_an_existing_exercise(theme: ThemeManager) -> None:
    original = WorkoutExercise(
        name="Goblet squat",
        sets=3,
        reps="8-12",
        load_note="16 kg",
        rest_seconds=90,
        notes="Chest up",
        position=2,
    )
    dialog = ExerciseDialog(theme, exercise=original)
    result = dialog.result_exercise()
    assert result.name == "Goblet squat"
    assert (result.sets, result.reps, result.load_note) == (3, "8-12", "16 kg")
    assert result.rest_seconds == 90
    assert result.notes == "Chest up"
    assert result.position == 2, "editing an exercise keeps its place in the plan"
    dialog.deleteLater()


# --------------------------------------------------------- starting a plan


def test_starting_a_plan_with_exercises_opens_the_session_logger(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan that lists exercises has sets worth writing down."""
    page = _training_page(window)
    opened: list[SessionDialog] = []
    monkeypatch.setattr(SessionDialog, "exec", lambda self: opened.append(self) or 0)

    card = next(c for c in page.findChildren(PlanCard) if c.plan.name == "Full body base")
    start = next(
        button
        for button in card.findChildren(QPushButton)
        if button.text() == "Start session"
    )
    start.click()

    assert opened, "the button must open the session logger"
    dialog = opened[0]
    assert dialog._title.text() == "Full body base"  # noqa: SLF001
    assert dialog._type.currentData() == "strength"  # noqa: SLF001
    assert dialog._duration.value() == 45  # noqa: SLF001
    assert dialog._workout_id == _plan_id(trained, "Full body base")  # noqa: SLF001

    # The plan's exercises arrive as rows to confirm, not as a record.
    assert [block.exercise_name for block in dialog._blocks] == [  # noqa: SLF001
        "Goblet squat",
        "Press-up",
        "Farmer carry",
    ]
    # Three prescribed sets of 8-12 become three rows starting at 8.
    squat = dialog._blocks[0]  # noqa: SLF001
    assert len(squat.rows) == 3
    assert [row.recorded_reps for row in squat.rows] == [8, 8, 8]
    assert [row.recorded_weight for row in squat.rows] == [None, None, None]


def test_starting_a_plan_without_exercises_opens_the_activity_form(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There would be no sets to log, so the quick form is the right one."""
    page = _training_page(window)
    opened: list[ActivityDialog] = []
    monkeypatch.setattr(ActivityDialog, "exec", lambda self: opened.append(self) or 0)

    page._start(_plan_id(trained, "Easy aerobic"))  # noqa: SLF001

    assert opened, "the button must open the activity form"
    dialog = opened[0]
    assert dialog._title.text() == "Easy aerobic"  # noqa: SLF001
    assert dialog._workout_id == _plan_id(trained, "Easy aerobic")  # noqa: SLF001


def test_a_session_recorded_from_a_plan_lands_in_the_activity_feed(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plan records an ordinary activity, not a parallel history."""
    page = _training_page(window)
    plan_id = _plan_id(trained, "Full body base")
    before = trained.activities.count()

    def record(self: SessionDialog) -> int:
        self._duration.setValue(50)  # noqa: SLF001
        return 1

    monkeypatch.setattr(SessionDialog, "exec", record)
    page._start(plan_id)  # noqa: SLF001

    assert trained.activities.count() == before + 1
    stored = trained.activities.list_for_workout(plan_id)
    assert len(stored) == 1
    assert stored[0].title == "Full body base"
    assert stored[0].duration_minutes == 50
    assert stored[0].activity_type == "strength"

    # The one feed, not a second one.
    window.navigate("activity")
    feed = window._pages["activity"]  # noqa: SLF001
    assert "Full body base" in [row.activity.title for row in feed.findChildren(ActivityRow)]


def test_a_recorded_session_shows_up_on_the_plan_that_produced_it(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    plan_id = _plan_id(trained, "Evening mobility")

    monkeypatch.setattr(SessionDialog, "exec", lambda self: 1)
    page._start(plan_id)  # noqa: SLF001

    card = next(c for c in page.findChildren(PlanCard) if c.plan.id == plan_id)
    assert card.plan.usage.sessions == 1
    text = _text_of(card)
    assert "Used once" in text
    assert "Not used yet" not in text

    untouched = next(c for c in page.findChildren(PlanCard) if c.plan.name == "Easy aerobic")
    assert "Not used yet" in _text_of(untouched)


def test_cancelling_the_activity_form_records_nothing(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    before = trained.activities.count()
    monkeypatch.setattr(SessionDialog, "exec", lambda self: 0)
    page._start(_plan_id(trained, "Full body base"))  # noqa: SLF001
    assert trained.activities.count() == before


def test_an_activity_logged_on_its_own_is_not_credited_to_a_plan(
    window: MainWindow, trained: DataContext
) -> None:
    page = _training_page(window)
    trained.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=TODAY,
            duration_minutes=45,
        )
    )
    page.reload()
    for card in page.findChildren(PlanCard):
        assert card.plan.usage.sessions == 0, (
            "a matching title is not evidence that a plan was used"
        )


def test_editing_a_recorded_session_keeps_it_attached_to_its_plan(
    window: MainWindow, trained: DataContext, theme: ThemeManager
) -> None:
    plan_id = _plan_id(trained, "Full body base")
    session = trained.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=TODAY,
            duration_minutes=45,
            workout_id=plan_id,
        )
    )
    dialog = ActivityDialog(theme, activity=session)
    dialog._duration.setValue(55)  # noqa: SLF001
    assert dialog.result_activity().workout_id == plan_id
    dialog.deleteLater()


# ----------------------------------------------------------------- deleting


def test_deleting_a_plan_removes_the_card_and_the_record(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    monkeypatch.setattr("pulse.ui.pages.training_page.confirm", lambda *a, **k: True)
    plan_id = _plan_id(trained, "Full body base")

    page._delete(plan_id)  # noqa: SLF001

    assert trained.workouts.get(plan_id) is None
    assert plan_id not in [card.plan.id for card in page.findChildren(PlanCard)]
    assert len(page.findChildren(PlanCard)) == 2


def test_a_refused_confirmation_keeps_the_plan(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    monkeypatch.setattr("pulse.ui.pages.training_page.confirm", lambda *a, **k: False)
    plan_id = _plan_id(trained, "Full body base")

    page._delete(plan_id)  # noqa: SLF001

    assert trained.workouts.get(plan_id) is not None
    assert len(page.findChildren(PlanCard)) == 3


def test_the_delete_question_says_what_happens_to_recorded_sessions(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _training_page(window)
    plan_id = _plan_id(trained, "Full body base")
    trained.activities.add(
        Activity(
            title="Full body base",
            activity_type="strength",
            occurred_on=TODAY - timedelta(days=1),
            duration_minutes=45,
            workout_id=plan_id,
        )
    )

    asked: list[str] = []

    def capture(_theme, *, title: str, question: str, **_kwargs: object) -> bool:
        asked.append(question)
        return False

    monkeypatch.setattr("pulse.ui.pages.training_page.confirm", capture)
    page._delete(plan_id)  # noqa: SLF001

    assert asked, "deleting a plan must be confirmed"
    assert "stay in your activity history" in asked[0]
    assert "3 exercises" in asked[0]


# ------------------------------------------------------------------ search


def test_the_header_search_finds_a_plan_and_opens_it(window: MainWindow) -> None:
    results = window._services.search.search("goblet")  # noqa: SLF001
    assert [r.kind for r in results] == ["Training"]
    assert results[0].title == "Full body base"

    window._open_search_result(results[0])  # noqa: SLF001
    assert window.current_page_key == "training"
    page = window._pages["training"]  # noqa: SLF001
    assert [card.plan.name for card in page.findChildren(PlanCard)] == ["Full body base"]


# --------------------------------------------------- the treadmill section


def _seed_treadmill(context: DataContext) -> None:
    for offset, minutes, distance, incline in (
        (0, 35, 6.8, 4.0),
        (3, 40, 7.5, 1.5),
        (9, 25, 4.0, None),
    ):
        context.activities.add(
            Activity(
                title="Treadmill session",
                activity_type="treadmill",
                occurred_on=TODAY - timedelta(days=offset),
                duration_minutes=minutes,
                distance_km=distance,
                incline_percent=incline,
            )
        )


def test_the_page_opens_on_plans(window: MainWindow) -> None:
    page = _training_page(window)
    assert page.section == "plans"
    # isVisibleTo, not isVisible: the fixture never shows the window, so
    # nothing in it is on screen and isVisible would be False either way.
    assert page._plans_host.isVisibleTo(page)  # noqa: SLF001
    assert not page._treadmill_host.isVisibleTo(page)  # noqa: SLF001


def test_switching_sections_swaps_what_is_on_screen(window: MainWindow) -> None:
    page = _training_page(window)
    page._sections.set_current("treadmill")  # noqa: SLF001
    page._on_section("treadmill")  # noqa: SLF001

    assert page.section == "treadmill"
    assert page._treadmill_host.isVisibleTo(page)  # noqa: SLF001
    assert not page._plans_host.isVisibleTo(page)  # noqa: SLF001
    # "Create plan" belongs to the library, not to a treadmill session.
    assert not page._create.isVisibleTo(page)  # noqa: SLF001


def test_an_empty_treadmill_section_says_so_and_offers_to_record(
    window: MainWindow,
) -> None:
    page = _training_page(window)
    page._on_section("treadmill")  # noqa: SLF001

    empty = page._treadmill_host.findChildren(EmptyState)  # noqa: SLF001
    assert len(empty) == 1
    assert "No treadmill sessions yet" in _text_of(empty[0])
    assert any(
        "Record a treadmill session" in button.text()
        for button in empty[0].findChildren(QPushButton)
    )


def test_recorded_sessions_fill_the_section(
    qt_app, trained: DataContext, settings: SettingsService
) -> None:
    _seed_treadmill(trained)
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(trained, settings))
    main_window.resize(1440, 900)
    try:
        page = _training_page(main_window)
        page._on_section("treadmill")  # noqa: SLF001

        assert page._overview is not None  # noqa: SLF001
        assert page._overview.summary.sessions == 3  # noqa: SLF001
        assert not page._treadmill_host.findChildren(EmptyState)  # noqa: SLF001

        rows = page._treadmill_host.findChildren(ActivityRow)  # noqa: SLF001
        assert len(rows) == 3

        text = _text_of(page._treadmill_host)  # noqa: SLF001
        assert "Personal records" in text
        assert "Furthest" in text and "7.5 km" in text
        assert "Steepest" in text and "4%" in text
    finally:
        _destroy(main_window, qt_app)


def test_a_record_nothing_measured_is_not_shown(
    qt_app, trained: DataContext, settings: SettingsService
) -> None:
    """One session with no distance: a longest, but no furthest or fastest."""
    trained.activities.add(
        Activity(
            title="Treadmill walk",
            activity_type="treadmill",
            occurred_on=TODAY,
            duration_minutes=20,
        )
    )
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(trained, settings))
    main_window.resize(1440, 900)
    try:
        page = _training_page(main_window)
        page._on_section("treadmill")  # noqa: SLF001
        text = _text_of(page._treadmill_host)  # noqa: SLF001
        assert "Longest session" in text
        assert "Furthest" not in text
        assert "Fastest average" not in text
        assert "Steepest" not in text
    finally:
        _destroy(main_window, qt_app)


def test_the_trend_switches_between_weeks_and_months(
    qt_app, trained: DataContext, settings: SettingsService
) -> None:
    _seed_treadmill(trained)
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    main_window = MainWindow(theme, Services.build(trained, settings))
    main_window.resize(1440, 900)
    try:
        page = _training_page(main_window)
        page._on_section("treadmill")  # noqa: SLF001
        assert page._grain_key == "week"  # noqa: SLF001
        weekly = page._trend._series  # noqa: SLF001
        assert weekly is not None and weekly.grain == "week"

        page._on_grain("month")  # noqa: SLF001
        monthly = page._trend._series  # noqa: SLF001
        assert monthly is not None and monthly.grain == "month"
        assert page._trend_caption.text()  # noqa: SLF001
    finally:
        _destroy(main_window, qt_app)


def test_opening_a_plan_from_search_returns_to_the_plans_section(
    window: MainWindow, trained: DataContext
) -> None:
    page = _training_page(window)
    page._on_section("treadmill")  # noqa: SLF001
    assert page.section == "treadmill"

    page.reveal_record(_plan_id(trained, "Evening mobility"))
    assert page.section == "plans"
    assert page._plans_host.isVisibleTo(page)  # noqa: SLF001


# ------------------------------------------------------------- the strength lab


def _strength_section(window: MainWindow) -> TrainingPage:
    page = _training_page(window)
    page._on_section("strength")  # noqa: SLF001
    return page


def _log(page: TrainingPage, day: date, name: str, weight: float | None, sets: int = 3) -> None:
    """Record a session through the page's own service, as the dialog does."""
    page._services.strength.log_session(  # noqa: SLF001
        Activity(
            title="Lower body",
            activity_type="strength",
            occurred_on=day,
            duration_minutes=45,
        ),
        [
            ExerciseSet(exercise_name=name, set_number=number, reps=8, weight_kg=weight)
            for number in range(1, sets + 1)
        ],
    )


def test_the_strength_lab_starts_empty_and_says_how_to_begin(
    window: MainWindow,
) -> None:
    page = _strength_section(window)
    assert page.section == "strength"

    states = [
        state
        for state in page._strength_host.findChildren(EmptyState)  # noqa: SLF001
        if state.isVisibleTo(page)
    ]
    assert len(states) == 1
    text = _text_of(states[0])
    assert "Nothing in the strength lab yet" in text
    # It must not pretend a figure exists before anything was logged.
    assert "0 kg" not in text


def test_adding_an_exercise_puts_it_in_the_catalogue(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _strength_section(window)

    def fill(self: CatalogueDialog) -> int:
        self._name.setText("Back squat")  # noqa: SLF001
        index = self._group.findData("legs")  # noqa: SLF001
        self._group.setCurrentIndex(index)  # noqa: SLF001
        self._equipment.setText("Barbell")  # noqa: SLF001
        return 1

    monkeypatch.setattr(CatalogueDialog, "exec", fill)
    page._add_exercise()  # noqa: SLF001

    stored = trained.exercises.list_all()
    assert [(entry.name, entry.muscle_group, entry.equipment) for entry in stored] == [
        ("Back squat", "legs", "Barbell")
    ]
    assert "Back squat" in _text_of(page._strength_host)  # noqa: SLF001


def test_a_name_already_in_the_catalogue_is_refused_on_the_form(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The student is told on the field, not by a lost second entry."""
    page = _strength_section(window)
    trained.exercises.add(Exercise(name="Back squat"))

    problems: list[str] = []
    attempts: list[int] = []

    def fill(self: CatalogueDialog) -> int:
        attempts.append(1)
        if len(attempts) > 1:  # the dialog reopens; give up the second time
            return 0
        self._name.setText("back SQUAT")  # noqa: SLF001
        return 1

    monkeypatch.setattr(CatalogueDialog, "exec", fill)
    monkeypatch.setattr(
        CatalogueDialog, "show_name_problem", lambda self, message: problems.append(message)
    )
    page._add_exercise()  # noqa: SLF001

    assert trained.exercises.count() == 1
    assert problems and "already in your exercises" in problems[0]


def test_logging_a_session_shows_its_sets_and_what_was_moved(
    window: MainWindow, trained: DataContext
) -> None:
    page = _strength_section(window)
    _log(page, TODAY, "Back squat", 40.0)
    page.reload()

    text = _text_of(page._strength_host)  # noqa: SLF001
    assert "Back squat" in text
    assert "960 kg" in text, "3 sets x 8 reps x 40 kg"
    assert trained.exercises.count() == 1, "the movement joined the catalogue"


def test_a_bodyweight_session_reports_no_weight_rather_than_zero(
    window: MainWindow,
) -> None:
    page = _strength_section(window)
    _log(page, TODAY, "Press-up", None)
    page.reload()

    text = _text_of(page._strength_host)  # noqa: SLF001
    assert "Press-up" in text
    assert "0 kg" not in text


def test_the_progression_chart_appears_once_there_is_something_to_plot(
    window: MainWindow,
) -> None:
    page = _strength_section(window)
    for offset, weight in ((14, 40.0), (7, 42.5), (0, 45.0)):
        _log(page, TODAY - timedelta(days=offset), "Back squat", weight)
    page.reload()

    charts = [
        chart
        for chart in page._strength_host.findChildren(ProgressionChart)  # noqa: SLF001
        if chart.isVisibleTo(page)
    ]
    assert len(charts) == 1
    assert "Heaviest set so far 45 kg" in _text_of(page._strength_host)  # noqa: SLF001


def test_a_movement_with_no_weights_plots_nothing_and_says_so(
    window: MainWindow,
) -> None:
    page = _strength_section(window)
    _log(page, TODAY, "Press-up", None)
    page.reload()

    assert not page._strength_host.findChildren(ProgressionChart)  # noqa: SLF001
    assert "No weights were recorded" in _text_of(page._strength_host)  # noqa: SLF001


def test_filtering_the_catalogue_narrows_it_without_losing_the_rest(
    window: MainWindow, trained: DataContext
) -> None:
    page = _strength_section(window)
    trained.exercises.add(Exercise(name="Back squat", muscle_group="legs"))
    trained.exercises.add(Exercise(name="Press-up", muscle_group="push"))
    page.reload()

    page._on_catalogue_group("legs")  # noqa: SLF001
    text = _text_of(page._strength_host)  # noqa: SLF001
    assert "Back squat" in text
    assert "Press-up" not in text
    assert trained.exercises.count() == 2, "filtering must not delete anything"

    page._on_catalogue_clear()  # noqa: SLF001
    assert "Press-up" in _text_of(page._strength_host)  # noqa: SLF001


def test_removing_an_exercise_keeps_the_sets_already_logged(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _strength_section(window)
    _log(page, TODAY, "Back squat", 40.0)
    page.reload()
    entry_id = trained.exercises.by_name("Back squat").id

    monkeypatch.setattr(
        "pulse.ui.pages.training_page.confirm", lambda *args, **kwargs: True
    )
    page._delete_exercise(entry_id)  # noqa: SLF001

    assert trained.exercises.count() == 0
    # The session and its sets are still there; only the link is gone.
    assert trained.activities.count() == 1
    kept = trained.exercise_sets.list_for_activity(trained.activities.list_recent(1)[0].id)
    assert [one.exercise_name for one in kept] == ["Back squat"] * 3
    assert all(one.exercise_id is None for one in kept)


def test_the_rest_timer_counts_down_and_stops(theme: ThemeManager) -> None:
    """It says the rest is up and stops, rather than starting anything."""
    timer = RestTimer(theme, seconds=3)
    finished: list[bool] = []
    timer.finished.connect(lambda: finished.append(True))

    timer.start()
    assert timer.running
    for _ in range(3):
        timer.tick()

    assert timer.remaining == 0
    assert not timer.running
    assert finished == [True]


def test_editing_a_logged_session_changes_it_rather_than_adding_another(
    window: MainWindow, trained: DataContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _strength_section(window)
    _log(page, TODAY, "Back squat", 40.0)
    page.reload()
    activity_id = trained.activities.list_recent(1)[0].id

    def heavier(self: SessionDialog) -> int:
        assert [block.exercise_name for block in self._blocks] == ["Back squat"]  # noqa: SLF001
        assert len(self._blocks[0].rows) == 3  # noqa: SLF001
        for row in self._blocks[0].rows:  # noqa: SLF001
            row.weight.setValue(45.0)
        return 1

    monkeypatch.setattr(SessionDialog, "exec", heavier)
    page._edit_logged(activity_id)  # noqa: SLF001

    assert trained.activities.count() == 1, "editing must not add a second session"
    stored = trained.exercise_sets.list_for_activity(activity_id)
    assert len(stored) == 3
    assert {one.weight_kg for one in stored} == {45.0}


# ------------------------------------------------- asking before removing

def _asking(monkeypatch, answer: bool) -> list[str]:
    """Stand in for the confirmation dialog and record what it was asked."""
    asked: list[str] = []

    def stub(_theme, *, title: str, question: str, confirm_text: str = "Delete", parent=None):
        asked.append(f"{title} {question}")
        return answer

    monkeypatch.setattr("pulse.ui.pages.training_page.confirm", stub)
    return asked


def test_deleting_a_recorded_session_asks_before_it_goes(
    window: MainWindow, trained: DataContext, monkeypatch
) -> None:
    session = trained.activities.add(
        Activity(
            title="Treadmill intervals",
            activity_type="treadmill",
            occurred_on=today_date(),
            duration_minutes=28,
        )
    )
    asked = _asking(monkeypatch, True)
    page = _training_page(window)

    page._delete_session(session.id)  # noqa: SLF001

    assert asked and "cannot be undone" in asked[0]
    assert trained.activities.get(session.id) is None


def test_a_session_is_kept_when_the_question_is_answered_no(
    window: MainWindow, trained: DataContext, monkeypatch
) -> None:
    session = trained.activities.add(
        Activity(
            title="Treadmill intervals",
            activity_type="treadmill",
            occurred_on=today_date(),
            duration_minutes=28,
        )
    )
    _asking(monkeypatch, False)
    page = _training_page(window)

    page._delete_session(session.id)  # noqa: SLF001

    assert trained.activities.get(session.id) is not None


def test_removing_a_catalogue_exercise_asks_and_says_what_is_kept(
    window: MainWindow, trained: DataContext, monkeypatch
) -> None:
    exercise = trained.exercises.add(Exercise(name="Goblet squat", muscle_group="legs"))
    asked = _asking(monkeypatch, True)
    page = _training_page(window)

    page._delete_exercise(exercise.id)  # noqa: SLF001

    assert asked and "Goblet squat" in asked[0]
    assert trained.exercises.get(exercise.id) is None


class TestTheToolbarWhenThereIsNothingToFilter:
    """A search box above the words "No training plans yet" sorts nothing.

    The distinction that matters: no plans *at all* means there is nothing to
    filter, so the toolbar goes. A filter that happens to match nothing is the
    opposite case - the toolbar is exactly what undoes it, so it stays. The
    Strength tab already did this; the Plans tab did not.
    """

    @staticmethod
    def _page(theme, context: DataContext, settings: SettingsService):
        from pulse.ui.navigation import NAV_PAGES
        from pulse.ui.pages.training_page import TrainingPage

        spec = next(page for page in NAV_PAGES if page.key == "training")
        return TrainingPage(spec, theme, Services.build(context, settings))

    def test_it_is_hidden_when_there_are_no_plans(
        self, theme, context: DataContext, settings: SettingsService
    ) -> None:
        page = self._page(theme, context, settings)
        page.on_show()
        assert page._plans_toolbar.isHidden()  # noqa: SLF001

    def test_it_appears_once_there_are_plans(
        self, theme, context: DataContext, settings: SettingsService
    ) -> None:
        from pulse.data.library import install_library

        install_library(context)
        page = self._page(theme, context, settings)
        page.on_show()
        assert not page._plans_toolbar.isHidden()  # noqa: SLF001

    def test_it_stays_when_a_filter_matches_nothing(
        self, theme, context: DataContext, settings: SettingsService
    ) -> None:
        from pulse.data.library import install_library

        install_library(context)
        page = self._page(theme, context, settings)
        page.on_show()
        page._on_search("nothing on earth matches this")  # noqa: SLF001
        assert not page._plans_toolbar.isHidden(), (  # noqa: SLF001
            "hiding it here would leave no way to clear the search"
        )
