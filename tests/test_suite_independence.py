"""The desktop tests must run with only the desktop's dependencies installed.

PULSE is two deployables that share a repository: the application a student
installs, and the account server somebody runs. They are tested by two jobs
with two sets of dependencies, and the desktop one does not have FastAPI,
uvicorn or argon2 - nor should it, because a student's installation does not.

This caught a real failure. A test checking a deployment configuration
imported ``pulse_server.app`` to find the API prefix. It passed on a development
machine with everything installed and failed on a runner that had installed
only the desktop requirements, with a ModuleNotFoundError thirteen frames deep
in a docstring. It now lives with the server's tests, where FastAPI exists.

The reverse direction is fine and deliberate: ``server/tests`` imports
``pulse.data.sync_schema`` to check the two halves agree on what can be
synced, and that module imports nothing beyond the standard library.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent

#: Importable only where the server's requirements are installed.
SERVER_ONLY = {"pulse_server", "fastapi", "uvicorn", "argon2", "jwt", "starlette"}


def imported_names(path: Path) -> set[str]:
    """Every top-level module name this file imports, at any depth."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


@pytest.mark.parametrize(
    "path", sorted(TESTS.glob("test_*.py")), ids=lambda p: p.name
)
def test_a_desktop_test_does_not_import_the_server(path: Path) -> None:
    offending = imported_names(path) & SERVER_ONLY
    assert not offending, (
        f"{path.name} imports {sorted(offending)}, which is only installed "
        "where the server's requirements are. It passes here and fails in the "
        "desktop CI job. Move it to server/tests/."
    )


def test_the_conftest_does_not_either() -> None:
    offending = imported_names(TESTS / "conftest.py") & SERVER_ONLY
    assert not offending, (
        f"tests/conftest.py imports {sorted(offending)}, which would break "
        "every desktop test rather than one."
    )


def test_the_guard_would_notice(tmp_path: Path) -> None:
    """The check is worth having only if it actually fires."""
    offender = tmp_path / "test_pretend.py"
    offender.write_text("from fastapi import FastAPI\n", encoding="utf-8")
    assert imported_names(offender) & SERVER_ONLY == {"fastapi"}
