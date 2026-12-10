"""Layout tests: nothing the user needs to read may be clipped.

Word wrapping is where a dark, card-dense interface goes wrong first. These
tests resize a real window to the resolutions the app claims to support and
assert that every visible label got at least the height its text needs.
"""

from __future__ import annotations

from typing import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop
from PySide6.QtWidgets import QLabel

from pulse.config.constants import MIN_WINDOW_SIZE
from pulse.data.context import DataContext
from pulse.services.registry import Services
from pulse.services.settings_service import SettingsService
from pulse.ui.main_window import MainWindow
from pulse.ui.navigation import NAV_PAGES
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import WrappingLabel
from pulse.ui.widgets.responsive_grid import ResponsiveGrid

#: Widths worth checking: a wide desktop, a half-screen window, and the
#: narrowest window the shell allows.
TEST_WIDTHS = (1440, 1180, MIN_WINDOW_SIZE[0])


def _settle(qt_app) -> None:
    for _ in range(4):
        qt_app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 250)


@pytest.fixture
def shown_window(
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
def test_the_dashboard_never_scrolls_sideways(shown_window, qt_app, width) -> None:
    shown_window.navigate("command_center")
    shown_window.resize(width, 760)
    _settle(qt_app)

    page = shown_window._pages["command_center"]  # noqa: SLF001
    scroll = page._scroll  # noqa: SLF001
    assert scroll.widget().width() <= scroll.viewport().width()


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
