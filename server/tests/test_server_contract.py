"""The server and the desktop client must agree on what can be synced.

A kind the client sends and the server refuses is the worst sort of failure:
the student is told syncing works, the first push succeeds for everything else,
and one kind of record quietly never leaves their computer. These tests import
both sides and compare them.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulse.data.sync_schema import NOT_SYNCED, SYNCED_KINDS  # noqa: E402
from pulse_server.sync import SYNCABLE_KINDS  # noqa: E402


def test_the_server_accepts_every_kind_the_client_sends():
    unknown = sorted(set(SYNCED_KINDS) - SYNCABLE_KINDS)
    assert not unknown, (
        f"The client syncs {unknown}, which the server would refuse. "
        "Add them to SYNCABLE_KINDS."
    )


def test_the_server_expects_nothing_the_client_never_sends():
    orphans = sorted(SYNCABLE_KINDS - set(SYNCED_KINDS))
    assert not orphans, (
        f"The server accepts {orphans}, which no client sends. Either the "
        "client stopped sending them or the whitelist was never tidied."
    )


def test_settings_are_not_syncable_on_either_side():
    """Window position and theme belong to the computer, not the student."""
    assert "setting" not in SYNCABLE_KINDS
    assert "user_settings" in NOT_SYNCED


@pytest.mark.parametrize("kind", sorted(SYNCED_KINDS))
def test_each_client_kind_is_named_the_same_on_the_server(kind):
    assert kind in SYNCABLE_KINDS
