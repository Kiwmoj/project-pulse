"""Layout tests: nothing the user needs to read may be clipped.

Word wrapping is where a dark, card-dense interface goes wrong first. These
tests resize a real window to the resolutions the app claims to support and
assert that every visible label got at least the height its text needs.
"""

from __future__ import annotations

from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel

from pulse.config.constants import MIN_WINDOW_SIZE
from pulse.data.context import DataContext
from pulse.data.demo_data import seed_demo_data
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.navigation import NAV_PAGES, page_for_key
from pulse.ui.pages.achievements_page import COLLECTION, QUESTS
from pulse.ui.pages.study_page import EXAMS_SECTION
from pulse.ui.widgets.achievement_tile import AchievementTile
from pulse.ui.widgets.quest_tile import QuestTile
from pulse.ui.widgets.stat_tile import StatTile
from pulse.ui.theme.palette import THEMES
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import WrappingLabel
from pulse.ui.widgets.notice_button import Notice
from pulse.ui.widgets.responsive_grid import ResponsiveGrid

#: Widths worth checking: a wide desktop, a half-screen window, and the
#: narrowest window the shell allows.
#: 880 is below the width at which the sidebar keeps its labels, so every
#: sweep covers both the full sidebar and the rail of icons.
TEST_WIDTHS = (1440, 1180, 880, MIN_WINDOW_SIZE[0])


def _settle(qt_app) -> None:
    for _ in range(4):
        qt_app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 250)


def _show(
    qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    theme = ThemeManager(qt_app, settings)
    theme.apply()
    window = MainWindow(theme, Services.build(context, settings))
    window.show()
    _settle(qt_app)
    yield window
    window.close()
    window.setParent(None)
    window.deleteLater()
    theme.setParent(None)
    theme.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()


@pytest.fixture
def shown_window(
    qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    yield from _show(qt_app, context, settings)


@pytest.fixture(params=sorted(THEMES))
def trained_window(
    request, qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    """A window on a library of real plans, in each theme in turn.

    An empty page cannot clip text that is not there, so the Training sweep
    runs against plans that have descriptions, exercises and recorded
    sessions - the content the page actually has to lay out.
    """
    settings.set_theme_key(request.param)
    _seed_training_library(context)
    yield from _show(qt_app, context, settings)


def _seed_training_library(context: DataContext) -> None:
    from datetime import date

    from pulse.data.models import Activity, Workout, WorkoutExercise
    from pulse.services.training_service import TrainingService

    service = TrainingService(context)
    plan = service.save(
        Workout(
            name="Full body base, built around Tuesday and Thursday practice",
            focus="strength",
            planned_minutes=45,
            notes=(
                "Squat, hinge, push, pull and carry, in that order. Keep the last "
                "set of every exercise two repetitions short of failure so the "
                "session does not eat into Thursday's practice."
            ),
        ),
        [
            WorkoutExercise(
                name="Goblet squat", sets=3, reps="8-12", load_note="16 kg", rest_seconds=90
            ),
            WorkoutExercise(
                name="Romanian deadlift",
                sets=3,
                reps="8-10",
                load_note="2 x 12 kg",
                rest_seconds=90,
                notes="Push the hips back rather than bending the knees.",
            ),
            WorkoutExercise(name="Press-up", sets=3, reps="to failure", rest_seconds=60),
        ],
    )
    service.save(
        Workout(name="Evening mobility", focus="mobility", planned_minutes=15),
        [WorkoutExercise(name="90/90 hip switch", sets=2, reps="8 each side")],
    )
    service.save(Workout(name="Easy aerobic", focus="cardio", planned_minutes=30))

    if plan.id is not None:
        context.activities.add(
            Activity(
                title="Full body base",
                activity_type="strength",
                occurred_on=date.today(),
                duration_minutes=50,
                workout_id=plan.id,
            )
        )


# --------------------------------------------------------------- the label itself


def test_a_wrapping_label_reserves_room_for_every_line(qt_app) -> None:
    label = WrappingLabel(
        "Record a session and this card starts tracking what you did, "
        "when you did it and how long it took."
    )
    label.show()
    label.resize(180, 10)
    _settle(qt_app)

    assert label.minimumHeight() >= label.heightForWidth(180)
    assert label.minimumHeight() > label.fontMetrics().height()
    label.deleteLater()


def test_a_wrapping_label_remeasures_when_its_text_changes(qt_app) -> None:
    label = WrappingLabel("Short.")
    label.show()
    label.resize(180, 10)
    _settle(qt_app)
    one_line = label.minimumHeight()

    label.setText("A much longer sentence that has to wrap across several lines "
                  "once the label is only a hundred and eighty pixels wide.")
    _settle(qt_app)

    assert label.minimumHeight() > one_line


def test_a_plain_label_is_not_given_a_minimum_height(qt_app) -> None:
    """Only wrapped labels opt in; single-line labels keep Qt's own sizing."""
    from pulse.ui.widgets.labels import body

    label = body("Single line")
    assert not isinstance(label, WrappingLabel)
    assert label.minimumHeight() == 0


# ------------------------------------------------------------------ every page


@pytest.mark.parametrize("width", TEST_WIDTHS)
@pytest.mark.parametrize("page_key", [spec.key for spec in NAV_PAGES])
def test_no_visible_text_is_clipped(shown_window, qt_app, page_key, width) -> None:
    shown_window.navigate(page_key)
    shown_window.resize(width, 760)
    _settle(qt_app)

    page = shown_window._pages[page_key]  # noqa: SLF001
    clipped = [
        (label.objectName(), label.width(), label.height(),
         label.heightForWidth(label.width()), label.text()[:40])
        for label in page.findChildren(QLabel)
        if label.isVisible()
        and label.wordWrap()
        and label.heightForWidth(label.width()) > label.height()
    ]
    assert clipped == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_a_notice_fits_the_header_without_pushing_anything_out(
    shown_window, qt_app, width
) -> None:
    """The notice area is never dropped for space, so it has to fit at 860 too.

    Everything else in the header gives something up as the window narrows.
    A notice cannot: hiding the one control that says a value was replaced is
    the fault it was built to fix. So the check is that it fits alongside the
    controls that are also never dropped - the search box and the profile.
    """
    shown_window.resize(width, 760)
    _settle(qt_app)
    header = shown_window._header  # noqa: SLF001
    header.set_notices([Notice(text="A value was replaced.", page="settings")])
    _settle(qt_app)

    notice = header.notice_button
    assert notice.isVisible()
    assert notice.width() > 0 and notice.height() > 0

    overflowing = [
        (child.objectName(), child.geometry().right(), header.width())
        for child in (notice, header._search_field, header._profile)  # noqa: SLF001
        if child.isVisible() and child.geometry().right() > header.width()
    ]
    assert overflowing == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
@pytest.mark.parametrize("page_key", [spec.key for spec in NAV_PAGES])
def test_no_label_collapses_to_nothing(shown_window, qt_app, page_key, width) -> None:
    shown_window.navigate(page_key)
    shown_window.resize(width, 760)
    _settle(qt_app)

    page = shown_window._pages[page_key]  # noqa: SLF001
    collapsed = [
        label.objectName()
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.text() and label.height() == 0
    ]
    assert collapsed == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
@pytest.mark.parametrize(
    "section",
    ["movement", "training", "study", "journey", "records", "report"],
)
def test_every_analytics_section_fits_the_window(
    populated_window, qt_app, width, section
) -> None:
    """Four sections, two grain buttons and a chart in each."""
    populated_window.resize(width, 760)
    populated_window.navigate("analytics")
    _settle(qt_app)

    page = populated_window._pages["analytics"]  # noqa: SLF001
    page._on_section(section)  # noqa: SLF001
    _settle(qt_app)

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_exams_section_fits_the_window(populated_window, qt_app, width) -> None:
    """Exam cards carry four buttons and a countdown badge."""
    populated_window.resize(width, 760)
    populated_window.navigate("study")
    _settle(qt_app)

    page = populated_window._pages["study"]  # noqa: SLF001
    page._on_section(EXAMS_SECTION)  # noqa: SLF001
    _settle(qt_app)

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_collection_fits_the_window(populated_window, qt_app, width) -> None:
    """The achievement grid is only reached by switching section, so the
    sweep over every page never sees it. It reflows to fewer columns rather
    than pushing the cards out of reach."""
    populated_window.resize(width, 760)
    populated_window.navigate("achievements")
    _settle(qt_app)

    page = populated_window._pages["achievements"]  # noqa: SLF001
    page._on_section(COLLECTION)  # noqa: SLF001
    _settle(qt_app)

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()
    tiles = [tile for tile in page.findChildren(AchievementTile) if tile.isVisible()]
    assert tiles
    assert all(tile.width() <= scroll.viewport().width() for tile in tiles)


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_quest_board_fits_the_window(populated_window, qt_app, width) -> None:
    """Quest cards carry buttons, so they are the widest tiles in the app."""
    populated_window.resize(width, 760)
    populated_window.navigate("achievements")
    _settle(qt_app)

    page = populated_window._pages["achievements"]  # noqa: SLF001
    page._on_section(QUESTS)  # noqa: SLF001
    _settle(qt_app)

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()
    tiles = [tile for tile in page.findChildren(QuestTile) if tile.isVisible()]
    assert tiles
    assert all(tile.width() <= scroll.viewport().width() for tile in tiles)


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_dashboard_never_scrolls_sideways(shown_window, qt_app, width) -> None:
    shown_window.navigate("command_center")
    shown_window.resize(width, 760)
    _settle(qt_app)

    page = shown_window._pages["command_center"]  # noqa: SLF001
    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()


# -------------------------------------------------- Training, with real plans


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_training_page_clips_nothing_in_any_theme(
    trained_window, qt_app, width
) -> None:
    trained_window.navigate("training")
    trained_window.resize(width, 760)
    _settle(qt_app)

    page = trained_window._pages["training"]  # noqa: SLF001
    clipped = [
        (label.objectName(), label.width(), label.height(),
         label.heightForWidth(label.width()), label.text()[:40])
        for label in page.findChildren(QLabel)
        if label.isVisible()
        and label.wordWrap()
        and label.heightForWidth(label.width()) > label.height()
    ]
    assert clipped == []

    collapsed = [
        label.objectName()
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.text() and label.height() == 0
    ]
    assert collapsed == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_training_page_never_scrolls_sideways(trained_window, qt_app, width) -> None:
    trained_window.navigate("training")
    trained_window.resize(width, 760)
    _settle(qt_app)

    page = trained_window._pages["training"]  # noqa: SLF001
    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_training_summary_keeps_at_least_one_column(
    trained_window, qt_app, width
) -> None:
    trained_window.navigate("training")
    trained_window.resize(width, 760)
    _settle(qt_app)

    page = trained_window._pages["training"]  # noqa: SLF001
    grids = page.findChildren(ResponsiveGrid)
    assert grids, "the library summary is built from a reflowing grid"
    assert all(grid.columns >= 1 for grid in grids)


# ------------------------------------------- every page, against real records


@pytest.fixture(params=sorted(THEMES))
def populated_window(
    request, qt_app, context: DataContext, settings: SettingsService
) -> Iterator[MainWindow]:
    """A window on a full set of demo records, in each theme in turn.

    The other sweeps run against an empty database, where a page cannot
    overflow because there is nothing on it. These ones carry the demo
    records plus a plan library, which is what the pages have to lay out in
    front of a real student.
    """
    settings.set_theme_key(request.param)
    seed_demo_data(context)
    _seed_training_library(context)
    yield from _show(qt_app, context, settings)


def _overflowing_pages(window: MainWindow, qt_app) -> list[str]:
    """Every page whose content is wider than the window can show."""
    too_wide: list[str] = []
    for spec in NAV_PAGES:
        window.navigate(spec.key)
        _settle(qt_app)
        scroll = getattr(window._pages[spec.key], "_scroll", None)  # noqa: SLF001
        if scroll is None:
            continue
        content = scroll.widget().width()
        viewport = scroll.viewport().width()
        if content > viewport:
            too_wide.append(f"{spec.key} needs {content} but has {viewport}")
    return too_wide


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_no_page_scrolls_sideways_with_real_records(
    populated_window, qt_app, width
) -> None:
    """Nothing is pushed out of reach at the smallest window we support.

    These pages have sideways scrolling switched off, so content wider than
    the viewport is not scrolled to - it is cut off and unreachable.
    """
    populated_window.resize(width, 760)
    _settle(qt_app)

    assert _overflowing_pages(populated_window, qt_app) == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_no_page_clips_text_with_real_records(populated_window, qt_app, width) -> None:
    populated_window.resize(width, 760)
    _settle(qt_app)

    clipped: list[str] = []
    for spec in NAV_PAGES:
        populated_window.navigate(spec.key)
        _settle(qt_app)
        page = populated_window._pages[spec.key]  # noqa: SLF001
        clipped.extend(
            f"{spec.key}/{label.objectName()}: {label.text()[:40]!r} "
            f"needs {label.heightForWidth(label.width())} has {label.height()}"
            for label in page.findChildren(QLabel)
            if label.isVisible()
            and label.wordWrap()
            and label.heightForWidth(label.width()) > label.height()
        )
    assert clipped == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_treadmill_section_fits_the_window(populated_window, qt_app, width) -> None:
    """The sweep above only ever sees the section a page opens on."""
    populated_window.resize(width, 760)
    populated_window.navigate("training")
    _settle(qt_app)

    page = populated_window._pages["training"]  # noqa: SLF001
    page._on_section("treadmill")  # noqa: SLF001
    _settle(qt_app)
    assert page.section == "treadmill"
    assert page._overview is not None  # noqa: SLF001
    assert page._overview.has_records, "the demo records include treadmill sessions"  # noqa: SLF001

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()

    clipped = [
        (label.objectName(), label.text()[:40])
        for label in page._treadmill_host.findChildren(QLabel)  # noqa: SLF001
        if label.isVisible()
        and label.wordWrap()
        and label.heightForWidth(label.width()) > label.height()
    ]
    assert clipped == []


@pytest.mark.parametrize("width", TEST_WIDTHS)
def test_the_strength_section_fits_the_window(populated_window, qt_app, width) -> None:
    """The catalogue rows and the progression chart have to reflow too."""
    populated_window.resize(width, 760)
    populated_window.navigate("training")
    _settle(qt_app)

    page = populated_window._pages["training"]  # noqa: SLF001
    page._on_section("strength")  # noqa: SLF001
    _settle(qt_app)
    assert page.section == "strength"
    catalogue = page._catalogue  # noqa: SLF001
    assert catalogue is not None
    assert catalogue.has_entries, "the demo records include logged sets"

    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()

    clipped = [
        (label.objectName(), label.text()[:40])
        for label in page._strength_host.findChildren(QLabel)  # noqa: SLF001
        if label.isVisible()
        and label.wordWrap()
        and label.heightForWidth(label.width()) > label.height()
    ]
    assert clipped == []


# ------------------------------------------------------------- the reflowing grid


def test_the_grid_reflows_from_its_own_width(qt_app) -> None:
    """Columns come from the width available, down to a single column."""
    grid = ResponsiveGrid(columns=3, min_item_width=200, gap=16)
    grid.set_widgets(WrappingLabel(f"item {index}") for index in range(3))
    grid.show()

    grid.resize(700, 200)
    _settle(qt_app)
    assert grid.columns == 3

    grid.resize(440, 200)
    _settle(qt_app)
    assert grid.columns == 2

    grid.resize(210, 200)
    _settle(qt_app)
    assert grid.columns == 1

    grid.deleteLater()


def test_the_dashboard_grids_keep_their_columns_at_the_minimum_width(
    shown_window, qt_app
) -> None:
    """Narrowing to 1024px must not push a dashboard grid below one column."""
    shown_window.navigate("command_center")
    page = shown_window._pages["command_center"]  # noqa: SLF001
    grids = page.findChildren(ResponsiveGrid)
    assert grids, "the dashboard is built from reflowing grids"

    shown_window.resize(1440, 760)
    _settle(qt_app)
    wide = [grid.columns for grid in grids]

    shown_window.resize(MIN_WINDOW_SIZE[0], 760)
    _settle(qt_app)
    narrow = [grid.columns for grid in grids]

    assert all(count >= 1 for count in narrow)
    assert all(n <= w for n, w in zip(narrow, wide))


def test_a_wrapped_label_gives_back_the_height_it_no_longer_needs(qt_app) -> None:
    """Reserved height must shrink as well as grow.

    ``QLabel.heightForWidth`` never reports less than the minimum height
    already set, so a label measured while it was narrow would keep that tall
    reservation for ever and leave a gap under the text once the window was
    wide. The label releases its minimum before measuring; this is the guard.
    """
    from PySide6.QtCore import QEventLoop

    from pulse.ui.widgets.labels import WrappingLabel

    label = WrappingLabel("A sentence long enough to wrap several times over.")
    label.show()
    label.resize(90, 10)
    label.setText("A sentence long enough to wrap several times over.")
    for _ in range(4):
        qt_app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
    narrow = label.minimumHeight()

    label.resize(1200, 400)
    for _ in range(4):
        qt_app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
    wide = label.minimumHeight()

    assert narrow > wide, "the label must release height it no longer needs"
    assert wide >= label.fontMetrics().height()
    label.deleteLater()


@pytest.mark.parametrize("page_key", [spec.key for spec in NAV_PAGES])
def test_a_page_never_prints_what_the_window_already_says(
    shown_window, qt_app, page_key: str
) -> None:
    """The page name belongs on screen once.

    The window's header carries the page's title and its one-line
    description. A page that prints them again puts the same sentence on
    screen twice, a few centimetres apart, which is what makes an interface
    look like a template rather than a page.
    """
    shown_window.navigate(page_key)
    shown_window.resize(1360, 860)
    _settle(qt_app)

    spec = page_for_key(page_key)
    page = shown_window.page(page_key)
    shown = {
        label.text().strip().casefold()
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.text().strip()
    }

    assert spec.title.casefold() not in shown, f"{page_key} repeats its title"
    if spec.subtitle:
        assert spec.subtitle.strip().casefold() not in shown, (
            f"{page_key} repeats its subtitle"
        )


def test_a_quiet_week_counts_zero_rather_than_shrugging(
    shown_window, qt_app
) -> None:
    """Nothing recorded is a counted zero, not a missing figure.

    Four dashes in a row read as a page that failed to load. The totals are
    genuinely nought, and saying so is both honest and finished-looking;
    a dash is kept for figures that do not exist at all, such as an average
    with nothing to average.
    """
    shown_window.navigate("command_center")
    _settle(qt_app)
    page = shown_window.page("command_center")

    values = [
        tile.value_text()
        for tile in page.findChildren(StatTile)
        if tile.isVisible()
    ]
    assert values, "the dashboard draws no figures at all"
    assert "-" not in values
    assert any(value.startswith("0") for value in values)


# ------------------------------------------------------- a smaller display


def test_the_sidebar_becomes_a_rail_rather_than_disappearing(
    shown_window, qt_app
) -> None:
    """Narrow enough and the labels go; the navigation never does.

    An application you cannot navigate is not a smaller version of itself,
    so every icon keeps its label as a tooltip and the rail stays put.
    """
    shown_window.resize(1440, 760)
    _settle(qt_app)
    sidebar = shown_window._sidebar  # noqa: SLF001
    assert not sidebar.is_compact
    full_width = sidebar.width()

    shown_window.resize(MIN_WINDOW_SIZE[0], MIN_WINDOW_SIZE[1])
    _settle(qt_app)
    assert sidebar.is_compact
    assert sidebar.isVisible()
    assert sidebar.width() < full_width

    for spec in NAV_PAGES:
        button = sidebar.button_for(spec.key)
        assert button is not None and button.isVisible()
        assert button.text() == ""
        assert spec.label in button.toolTip()


def test_the_window_never_opens_bigger_than_the_screen(shown_window) -> None:
    """Pulse draws its own close button, so it must stay on the display.

    A window taller than the desktop takes its title bar - and the only way
    to close it - off the edge with it. Fitting the screen therefore wins
    over the minimum size, which is lowered to match if it has to be.
    """
    available = QGuiApplication.primaryScreen().availableGeometry()
    for asked in ((1360, 860), (4000, 3000), (900, 4000)):
        width, height = shown_window.fit_to_screen(*asked)
        assert width <= available.width()
        assert height <= available.height()

    shown_window.resize(*shown_window.fit_to_screen(4000, 3000))
    geometry = shown_window.frameGeometry()
    assert geometry.width() <= available.width()
    assert geometry.height() <= available.height()


def test_the_header_keeps_the_two_controls_that_have_no_other_route(
    shown_window, qt_app
) -> None:
    """The date can go and the subtitle can go. Search and Settings cannot.

    Everything the header drops as it narrows is written somewhere else on
    the page; these two are not.
    """
    header = shown_window._header  # noqa: SLF001
    for width in TEST_WIDTHS:
        shown_window.resize(width, 700)
        _settle(qt_app)
        assert header._search_field.isVisible(), width  # noqa: SLF001
        assert header._profile.isVisible(), width  # noqa: SLF001
