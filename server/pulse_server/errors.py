"""Errors the API turns into responses.

Each carries a status, a short machine-readable code the desktop client can
branch on, and a message written to be shown to a student unchanged. Nothing
here leaks whether an email address is registered: that is handled by the
callers, which answer identically for a known and an unknown address.
"""

from __future__ import annotations


class ApiError(Exception):
    """An error with a status and a message safe to show the person."""

    status = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status

    def as_payload(self) -> dict[str, str]:
        return {"error": self.code, "detail": self.message}


class ValidationFailed(ApiError):
    status = 422
    code = "validation_failed"


class NotAuthenticated(ApiError):
    status = 401
    code = "not_authenticated"


class SignInFailed(ApiError):
    status = 401
    code = "sign_in_failed"


class Forbidden(ApiError):
    status = 403
    code = "forbidden"


class EmailNotVerified(Forbidden):
    code = "email_not_verified"


class ConsentRequired(Forbidden):
    code = "guardian_consent_required"


class NotFound(ApiError):
    status = 404
    code = "not_found"


class Conflict(ApiError):
    status = 409
    code = "conflict"


class TooManyAttempts(ApiError):
    status = 429
    code = "too_many_attempts"


class ServiceUnavailable(ApiError):
    status = 503
    code = "unavailable"
