"""Signing in with Google, done on the server rather than in the application.

The usual way a desktop application does this is to embed a Google client id
and secret and talk to Google directly. Google permits it and calls the secret
not-really-secret. It is still the wrong shape for something distributed
through an app store: a package can be unpacked, and a credential shipped
inside every copy is a credential everybody has.

So the browser goes to the PULSE server, the server talks to Google, and the
desktop application gets back a one-time code it swaps for ordinary PULSE
tokens. The Google credentials live in one place, belonging to whoever runs
the server, and the application ships none.

Two things this does **not** do, both deliberate:

* **It does not learn anybody's age.** Google will not tell you, and no amount
  of wanting to changes that. A new account signing in with Google is still
  asked for a birth year before it can sync, and still needs a guardian's
  approval under the consent age. Google vouching for an email address says
  nothing about how old its owner is.
* **It does not ask Google for anything beyond identity.** The scopes are
  openid, email and profile. Not contacts, not calendar, not Drive. A sign-in
  button that asks to read your mail is how people learn to click through
  consent screens without reading them.
"""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

import jwt
from jwt import PyJWKClient

from pulse_server.errors import ApiError, ValidationFailed

#: Where Google publishes the keys its identity tokens are signed with.
GOOGLE_JWKS = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"

#: Both spellings are valid in a Google identity token.
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

#: Identity and nothing else.
SCOPES = "openid email profile"

#: How long the one-time code handed back to the desktop application lives.
#: Long enough to cross a loopback socket, short enough that a code left in a
#: browser history is useless.
CODE_TTL_SECONDS = 120


class GoogleSignInUnavailable(ApiError):
    status = 503
    code = "google_not_configured"


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    """What Google is willing to say about somebody. Note the absence of age."""

    subject: str
    email: str
    email_verified: bool
    display_name: str

    @property
    def usable(self) -> bool:
        return bool(self.email and self.email_verified)


def authorisation_url(*, client_id: str, redirect_uri: str, state: str) -> str:
    """Where to send the browser."""
    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            # Ask every time rather than silently reusing whoever is signed in
            # to the browser. On a shared school computer the previous student
            # is often still signed in, and silently adopting their identity is
            # the worst possible failure here.
            "prompt": "select_account",
            "access_type": "online",
        }
    )
    return f"{GOOGLE_AUTH}?{query}"


def exchange_code(
    *, code: str, client_id: str, client_secret: str, redirect_uri: str
) -> str:
    """Swap Google's authorisation code for an identity token."""
    body = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        GOOGLE_TOKEN,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            payload = json.loads(answer.read())
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read() or b"{}").get("error_description", "")
        except (json.JSONDecodeError, ValueError, OSError):
            pass
        raise ValidationFailed(
            f"Google refused the sign-in. {detail}".strip(),
            code="google_exchange_failed",
        ) from None
    except urllib.error.URLError:
        raise ValidationFailed(
            "Could not reach Google to finish signing in.",
            code="google_unreachable",
            status=503,
        ) from None

    token = payload.get("id_token")
    if not token:
        raise ValidationFailed(
            "Google did not return an identity token.", code="google_no_id_token"
        )
    return str(token)


def read_identity(
    id_token: str, *, client_id: str, jwks_client: PyJWKClient | None = None
) -> GoogleIdentity:
    """Verify a Google identity token and return what it says.

    Verified properly: the signature against Google's published keys, the
    audience against our own client id, and the issuer. Decoding it without
    checking the signature would accept a token anybody could write.
    """
    client = jwks_client or PyJWKClient(GOOGLE_JWKS)
    try:
        key = client.get_signing_key_from_jwt(id_token).key
    except Exception as error:  # noqa: BLE001 - any failure here is a refusal
        raise ValidationFailed(
            "Could not check Google's signature on that sign-in.",
            code="google_key_failed",
        ) from error

    try:
        claims = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=client_id,
            options={"require": ["exp", "iat", "aud", "iss", "sub"]},
        )
    except jwt.InvalidAudienceError:
        raise ValidationFailed(
            "That Google sign-in was for a different application.",
            code="google_wrong_audience",
        ) from None
    except jwt.ExpiredSignatureError:
        raise ValidationFailed(
            "That Google sign-in has expired. Try again.", code="google_expired"
        ) from None
    except jwt.InvalidTokenError as error:
        raise ValidationFailed(
            "That Google sign-in could not be read.", code="google_bad_token"
        ) from error

    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise ValidationFailed(
            "That sign-in did not come from Google.", code="google_bad_issuer"
        )

    identity = GoogleIdentity(
        subject=str(claims.get("sub", "")),
        email=str(claims.get("email", "")).strip().casefold(),
        email_verified=bool(claims.get("email_verified")),
        display_name=str(claims.get("name") or "").strip(),
    )
    if not identity.email:
        raise ValidationFailed(
            "That Google account has no email address attached.",
            code="google_no_email",
        )
    if not identity.email_verified:
        # Google itself does not consider the address confirmed, so neither
        # can we - the whole value of this route is that Google has already
        # checked.
        raise ValidationFailed(
            "Google has not confirmed that email address.",
            code="google_email_unverified",
        )
    return identity


def new_state() -> str:
    """Opaque value tying a callback back to the request that started it."""
    return secrets.token_urlsafe(24)
