"""Fixtures for the server tests.

The server is a separate package that lives beside the desktop application
rather than inside it, so its directory goes on the path here. Every test gets
its own in-memory database: nothing a test does can reach a real one.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from pulse_server.accounts import Accounts  # noqa: E402
from pulse_server.config import Settings, load_settings  # noqa: E402
from pulse_server.storage import Store  # noqa: E402
from pulse_server.sync import SyncStore  # noqa: E402
from pulse_server.telemetry import Telemetry  # noqa: E402

ADMIN_TOKEN = "token-for-tests-only"
STRONG_PASSWORD = "a long enough pass phrase"


@pytest.fixture
def settings() -> Settings:
    return load_settings(environ={"PULSE_DEV_MODE": "1"})


@pytest.fixture
def store() -> Store:
    store = Store(":memory:")
    store.create_schema()
    yield store
    store.close()


@pytest.fixture
def accounts(store: Store, settings: Settings) -> Accounts:
    return Accounts(store, settings)


@pytest.fixture
def sync(store: Store) -> SyncStore:
    return SyncStore(store)


@pytest.fixture
def telemetry(store: Store) -> Telemetry:
    return Telemetry(store)


@pytest.fixture
def client(store: Store, settings: Settings, monkeypatch):
    """A TestClient over an app with its own in-memory database."""
    from fastapi.testclient import TestClient

    from pulse_server.app import create_app

    monkeypatch.setenv("PULSE_ADMIN_TOKEN", ADMIN_TOKEN)
    app = create_app(settings, store=store)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def this_year() -> int:
    from pulse_server.security import now

    return now().year
