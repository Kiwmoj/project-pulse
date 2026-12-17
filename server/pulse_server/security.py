"""Password hashing, token minting and the small checks around them.

Two kinds of token, for two different reasons:

*Access tokens* are signed JWTs with a short life. Checking one costs no
database read, which is what makes them cheap enough to send with every
request. The cost is that they cannot be withdrawn before they expire, so
they are kept short-lived.

*Refresh tokens* are long random strings, stored only as a SHA-256 hash, and
rotated every time they are used. Because the server holds them it can revoke
them, which is what makes "sign out everywhere" and "someone stole my laptop"
answerable. A refresh token presented twice is treated as theft: the whole
family is revoked, because either the client or an attacker is replaying one
and the server cannot tell which.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Argon2id with argon2-cffi's defaults, which track the current OWASP advice.
# time_cost 3 / memory 64 MiB is comfortable on a small server and expensive
# enough that a leaked database is not a password list.
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

ALGORITHM = "HS256"

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 1024  # argon2 is fine with long input; this stops abuse.

# Below this, an email local part is too short to be worth checking for.
MIN_LOCAL_PART_TO_CHECK = 4

# Passwords people pick for a school account, in the order they pick them.
_OBVIOUS_PASSWORDS = frozenset(
    {
        "password", "password1", "password123", "passw0rd", "letmein",
        "qwerty", "qwerty123", "qwertyuiop", "11111111", "123456789",
        "1234567890", "iloveyou", "welcome", "welcome1", "admin123",
        "football", "basketball", "superman", "trustno1", "sunshine",
        "princess", "dragon123", "monkey123", "abc12345", "pulse123",
        "changeme", "secret123", "test1234", "student1", "school123",
    }
)


class PasswordRejected(ValueError):
    """The password cannot be used, with a reason safe to show the person."""


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int


def now() -> datetime:
    """Current UTC time. One place, so tests can reason about expiry."""
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ passwords


def check_password_quality(password: str, *, email: str = "") -> None:
    """Raise :class:`PasswordRejected` if the password is too weak to accept.

    Length does most of the work. The rest catches the handful of choices that
    are weak however long they are: the password being the email address, or
    one of the strings that top every breach list.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordRejected(
            f"Use at least {MIN_PASSWORD_LENGTH} characters. "
            "A short phrase you can remember beats a short word you cannot."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordRejected(
            f"That is longer than {MAX_PASSWORD_LENGTH} characters."
        )
    if password.strip() != password:
        raise PasswordRejected(
            "The password starts or ends with a space, which is easy to lose "
            "when typing it again."
        )
    folded = password.casefold()
    if folded in _OBVIOUS_PASSWORDS:
        raise PasswordRejected(
            "That password appears on every list of common passwords. "
            "Choose something else."
        )
    if email:
        local = email.split("@", 1)[0].casefold()
        # Only meaningful local parts are checked. A one or two character one
        # ("j@school.test") appears inside almost any phrase, and checking it
        # would leave that person unable to choose a password at all.
        if len(local) >= MIN_LOCAL_PART_TO_CHECK and local in folded:
            raise PasswordRejected(
                "The password contains your email address, which is the first "
                "thing anyone would try."
            )
    if len(set(folded)) < 4:
        raise PasswordRejected(
            "That password repeats only a few different characters."
        )


def hash_password(password: str) -> str:
    """Hash a password for storage. Never store or log the input."""
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> tuple[bool, str | None]:
    """Check a password.

    Returns ``(ok, replacement_hash)``. The replacement is set when the stored
    hash used weaker parameters than the server now uses, so the caller can
    upgrade it while it holds a correct password in hand.
    """
    try:
        _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, None
    try:
        if _hasher.check_needs_rehash(stored_hash):
            return True, _hasher.hash(password)
    except InvalidHashError:  # pragma: no cover - verify would have raised
        return True, None
    return True, None


def dummy_verify() -> None:
    """Spend the same time as a real check, for accounts that do not exist.

    Without this, a wrong email answers faster than a wrong password and the
    difference tells an attacker which emails are registered.
    """
    try:
        _hasher.verify(
            "$argon2id$v=19$m=65536,t=3,p=4$"
            "c29tZXNhbHRzb21lc2FsdA$8Z9wQFk0F0mYvKQ0YcF0rQ0rF8kYwQ0F0mYvKQ0YcF0",
            "not-the-password",
        )
    except Exception:  # noqa: BLE001 - the point is the time spent, not the result
        pass


# --------------------------------------------------------------------- tokens


def mint_access_token(
    *, secret: str, subject: int, email: str, minutes: int, session_id: str
) -> tuple[str, int]:
    """Sign a short-lived access token. Returns the token and its lifetime."""
    issued = now()
    expires = issued + timedelta(minutes=minutes)
    payload = {
        "sub": str(subject),
        "email": email,
        "sid": session_id,
        "iat": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
        "typ": "access",
    }
    token = jwt.encode(payload, secret, algorithm=ALGORITHM)
    return token, minutes * 60


class TokenInvalid(ValueError):
    """The access token is missing, malformed, expired or not ours."""


def read_access_token(token: str, *, secret: str) -> dict:
    """Verify an access token and return its claims."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenInvalid("That sign-in has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenInvalid("That sign-in could not be read.") from exc
    if claims.get("typ") != "access":
        raise TokenInvalid("That is not an access token.")
    return claims


def new_refresh_token() -> str:
    """A fresh opaque refresh token."""
    return secrets.token_urlsafe(48)


def fingerprint(token: str) -> str:
    """Storage form of an opaque token.

    SHA-256 and not Argon2 on purpose: these are 48 random bytes, not a chosen
    password, so there is nothing to brute-force and the lookup has to be fast
    enough to do on every refresh.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(stored_fingerprint: str, presented: str) -> bool:
    """Compare in constant time."""
    return hmac.compare_digest(stored_fingerprint, fingerprint(presented))


def new_link_token() -> str:
    """A single-use token for an emailed verification, consent or reset link."""
    return secrets.token_urlsafe(32)


# ---------------------------------------------------------------------- email

_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalise_email(email: str) -> str:
    """Trim and lower-case an address so one person has one account.

    The whole address is folded, local part included. The standard says the
    local part is case-sensitive, but no mail provider students actually use
    treats it that way, and the alternative is worse: a student who typed
    ``Sam@school.test`` on the school computer and ``sam@school.test`` at home
    would get two accounts, see an empty history on one of them, and have no
    way to merge them.
    """
    cleaned = email.strip()
    if len(cleaned) > 254 or not _EMAIL_SHAPE.match(cleaned):
        raise ValueError("That does not look like an email address.")
    return cleaned.casefold()
