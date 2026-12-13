"""Application error hierarchy.

Every failure the application raises on purpose derives from :class:`PulseError`
and carries a message that is safe to show to a user. Low-level exceptions
(``sqlite3.Error``, ``pydantic.ValidationError``) are wrapped at the boundary of
the data layer so the UI never has to know about storage internals.
"""

from __future__ import annotations


class PulseError(Exception):
    """Base class for all expected application errors.

    Parameters
    ----------
    message:
        Human-readable description, suitable for display in the UI.
    detail:
        Optional technical detail for the log file.
    """

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __str__(self) -> str:  # pragma: no cover - trivial
        if self.detail:
            return f"{self.message} ({self.detail})"
        return self.message


class ConfigurationError(PulseError):
    """The application was started with an unusable configuration."""


class DatabaseError(PulseError):
    """A storage operation failed."""


class MigrationError(DatabaseError):
    """The database schema could not be brought to the expected version."""


class RepositoryError(DatabaseError):
    """A repository could not complete a read or write."""


class RecordNotFoundError(RepositoryError):
    """A record was requested by identifier but does not exist."""


class DuplicateRecordError(RepositoryError):
    """A record was written that an existing one already stands for.

    Carries a message meant to be read by the student, because the interface
    shows it on the field that caused it rather than translating it again.
    """


class ValidationError(PulseError):
    """User-supplied or stored data failed validation."""
