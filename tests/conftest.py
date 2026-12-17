"""Shared test fixtures.

Qt is forced onto the ``offscreen`` platform before any Qt module is imported,
so the suite runs on a build server or over a remote session with no display.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
import sqlite3
from pathlib import Path
from typing import Iterator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from pulse.config.app_config import AppConfig  # noqa: E402
from pulse.config.constants import ENV_DATA_DIR  # noqa: E402
from pulse.data.context import DataContext  # noqa: E402
from pulse.data.database import Database  # noqa: E402
from pulse.data.migrations import migrate  # noqa: E402
from pulse.data.models import Activity, SchoolScheduleEntry  # noqa: E402
from pulse.services.settings_service import SettingsService  # noqa: E402


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An isolated data directory, also exported through the env override."""
    directory = tmp_path / "pulse-data"
    directory.mkdir()
    monkeypatch.setenv(ENV_DATA_DIR, str(directory))
    return directory


@pytest.fixture
def config(data_dir: Path) -> AppConfig:
    return AppConfig(data_dir=data_dir, log_level="WARNING", log_to_console=False)


@pytest.fixture(scope="session")
def _migrated_template() -> Iterator[sqlite3.Connection]:
    """One migrated database, built once, copied by every test that needs one.

    The migration chain builds 48 triggers and costs about 90 ms. Paying that
    per test added a quarter of an hour to the suite. SQLite's own backup API
    copies pages, including the header that carries user_version, so a copy is
    indistinguishable from a freshly migrated database and takes a millisecond.
    """
    source = Database(":memory:")
    source.connect()
    migrate(source)
    template = sqlite3.connect(":memory:")
    source.connect().backup(template)
    source.close()
    yield template
    template.close()


@pytest.fixture
def memory_db(_migrated_template: sqlite3.Connection) -> Iterator[Database]:
    """A migrated in-memory database, copied from the session template."""
    db = Database(":memory:")
    _migrated_template.backup(db.connect())
    yield db
    db.close()


@pytest.fixture
def file_db(data_dir: Path) -> Iterator[Database]:
    """A migrated database backed by a real file, for persistence tests."""
    db = Database(data_dir / "pulse.db")
    db.connect()
    migrate(db)
    yield db
    db.close()


@pytest.fixture
def context(memory_db: Database) -> DataContext:
    return DataContext(memory_db)


@pytest.fixture
def settings(context: DataContext) -> SettingsService:
    return SettingsService(context)


@pytest.fixture
def today() -> date:
    return date(2026, 3, 11)  # a Wednesday, so week-start handling is visible


@pytest.fixture
def seeded(context: DataContext, today: date) -> DataContext:
    """A context with a small, known set of records."""
    context.activities.add_many(
        [
            Activity(
                title="Morning run",
                activity_type="run",
                occurred_on=today,
                duration_minutes=30,
                intensity="high",
            ),
            Activity(
                title="Mobility",
                activity_type="mobility",
                occurred_on=today,
                duration_minutes=15,
                intensity="low",
            ),
            Activity(
                title="Walk",
                activity_type="walk",
                occurred_on=today - timedelta(days=1),
                duration_minutes=20,
                intensity="low",
            ),
            Activity(
                title="Football",
                activity_type="sport",
                occurred_on=today - timedelta(days=2),
                duration_minutes=60,
                intensity="high",
            ),
        ]
    )
    context.schedule.add(
        SchoolScheduleEntry(
            title="Biology",
            subject="Science",
            day_of_week=today.weekday(),
            start_time="08:30",
            end_time="09:20",
            location="Lab 2",
        )
    )
    context.schedule.add(
        SchoolScheduleEntry(
            title="Mathematics",
            day_of_week=today.weekday(),
            start_time="14:00",
            end_time="15:00",
        )
    )
    return context


@pytest.fixture(scope="session")
def qt_app():
    """One QApplication for the whole session, as Qt requires."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
