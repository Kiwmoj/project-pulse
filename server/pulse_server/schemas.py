"""Request and response shapes.

Pydantic does the structural checking so the route functions only deal with
decisions. Anything about *meaning* - whether a password is strong enough,
whether somebody is old enough - lives in :mod:`pulse_server.accounts`, because
those answers need the server's configuration and the database.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    """Reject unexpected fields rather than ignoring them."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ----------------------------------------------------------------- requests


class RegisterRequest(Strict):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=1024)
    display_name: str = Field(max_length=120)
    birth_year: int = Field(ge=1900, le=2200)
    guardian_email: str | None = Field(default=None, max_length=254)
    device_label: str = Field(default="", max_length=120)


class LoginRequest(Strict):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=1024)
    device_label: str = Field(default="", max_length=120)


class RefreshRequest(Strict):
    refresh_token: str = Field(min_length=1, max_length=256)


class EmailRequest(Strict):
    email: str = Field(max_length=254)


class ResetConfirmRequest(Strict):
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordRequest(Strict):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class CloseAccountRequest(Strict):
    password: str = Field(min_length=1, max_length=1024)
    erase_synced_records: bool = True


class GoogleExchangeRequest(Strict):
    code: str = Field(min_length=1, max_length=256)
    #: Required only when the account does not exist yet. Google will not tell
    #: anybody an age, so PULSE has to ask.
    birth_year: int | None = Field(default=None, ge=1900, le=2200)
    guardian_email: str | None = Field(default=None, max_length=254)
    device_label: str = Field(default="", max_length=120)


class SyncRecordIn(Strict):
    kind: str = Field(max_length=40)
    uuid: str = Field(min_length=1, max_length=64)
    payload: Any = None
    updated_at: str = Field(min_length=1, max_length=40)
    deleted: bool = False


class PushRequest(Strict):
    records: list[SyncRecordIn] = Field(default_factory=list, max_length=1000)
    device_label: str = Field(default="", max_length=120)


class ClientInfoIn(Strict):
    install_id: str = Field(min_length=8, max_length=64)
    app_version: str = Field(max_length=32)
    platform: str = Field(max_length=32)
    schema_version: int | None = None


class EventIn(Strict):
    kind: str = Field(max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)
    occurred_at: str | None = Field(default=None, max_length=40)


class EventsRequest(Strict):
    client: ClientInfoIn
    events: list[EventIn] = Field(default_factory=list, max_length=500)


class FeedbackRequest(Strict):
    client: ClientInfoIn
    message: str = Field(min_length=1, max_length=4000)
    rating: int | None = Field(default=None, ge=1, le=5)
    category: Literal["bug", "idea", "confusing", "praise", "other"] | None = None
    contact: str | None = Field(default=None, max_length=254)


class ForgetRequest(Strict):
    install_id: str = Field(min_length=8, max_length=64)


# ---------------------------------------------------------------- responses


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class AccountResponse(BaseModel):
    id: int
    email: str
    display_name: str
    birth_year: int
    email_verified: bool
    guardian_consent_required: bool
    guardian_consent_given: bool
    can_sync: bool
    created_at: str
