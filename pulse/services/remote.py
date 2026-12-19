"""Talking to the account server.

Written against the standard library on purpose. PULSE works with no account
and no network, and adding an HTTP library to the desktop package for a feature
most students will never switch on would put it in the installer, in the
licence list and in the attack surface of every copy. ``urllib`` is enough for
a JSON API.

Everything here blocks. Nothing here touches Qt. The interface runs these calls
on a worker thread, which is why this module can afford to be this plain.
"""

from __future__ import annotations

import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from pulse.core.logging_setup import get_logger

logger = get_logger(__name__)

USER_AGENT = "PULSE-desktop"
DEFAULT_TIMEOUT = 20.0


class RemoteError(Exception):
    """Something went wrong talking to the server.

    ``message`` is written to be shown to a student. ``code`` is the server's
    machine-readable reason where there was one, so the interface can act on
    specific cases such as a withdrawn consent.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "",
        status: int = 0,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.retryable = retryable


class NotSignedIn(RemoteError):
    """The server refused the token. The interface should ask for a sign-in."""


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    body: Any
    headers: dict[str, str] = field(default_factory=dict)


def _describe_network_failure(error: Exception, url: str) -> RemoteError:
    """Turn a connection problem into something a student can act on."""
    host = urllib.parse.urlparse(url).hostname or "the server"
    reason = getattr(error, "reason", error)

    if isinstance(reason, ssl.SSLCertVerificationError):
        return RemoteError(
            f"Could not verify that this really is {host}. PULSE will not send "
            "your password over a connection it cannot check.",
            code="tls_failed",
        )
    if isinstance(reason, socket.timeout) or isinstance(error, socket.timeout):
        return RemoteError(
            f"{host} did not answer in time. Your records are safe on this "
            "computer; PULSE will try again later.",
            code="timeout",
            retryable=True,
        )
    if isinstance(reason, socket.gaierror):
        return RemoteError(
            f"Could not find {host}. Check the address in Settings, and that "
            "this computer is online.",
            code="dns_failed",
            retryable=True,
        )
    return RemoteError(
        f"Could not reach {host}. Your records are safe on this computer; "
        "PULSE will try again later.",
        code="unreachable",
        retryable=True,
    )


class RemoteClient:
    """One server, and the calls PULSE makes to it."""

    def __init__(self, base_url: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------- plumbing

    def _url(self, path: str, params: dict[str, Any] | None = None) -> str:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        return url

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        params: dict[str, Any] | None = None,
        token: str | None = None,
        timeout: float | None = None,
    ) -> Response:
        url = self._url(path, params)
        data = None
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"

        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(
                request, timeout=timeout or self.timeout
            ) as answer:
                raw = answer.read()
                return Response(
                    status=answer.status,
                    body=json.loads(raw) if raw else None,
                    headers={k.lower(): v for k, v in answer.headers.items()},
                )
        except urllib.error.HTTPError as error:
            raise self._from_http_error(error) from None
        except urllib.error.URLError as error:
            raise _describe_network_failure(error, url) from None
        except (TimeoutError, socket.timeout) as error:
            raise _describe_network_failure(error, url) from None
        except json.JSONDecodeError:
            raise RemoteError(
                "The server sent something PULSE could not read. Check that "
                "the address in Settings points at a PULSE server.",
                code="bad_response",
            ) from None

    @staticmethod
    def _from_http_error(error: urllib.error.HTTPError) -> RemoteError:
        detail = ""
        code = ""
        try:
            payload = json.loads(error.read() or b"{}")
            if isinstance(payload, dict):
                code = str(payload.get("error", ""))
                detail = str(payload.get("detail", ""))
        except (json.JSONDecodeError, ValueError, OSError):
            pass

        status = error.code
        message = detail or f"The server answered {status}."

        if status in (401, 403) and code in {
            "not_authenticated",
            "token_invalid",
            "session_revoked",
            "account_gone",
            "refresh_unknown",
            "refresh_expired",
            "refresh_reused",
        } or code.startswith("refresh_"):
            return NotSignedIn(message, code=code, status=status)
        if status == 429:
            return RemoteError(message, code=code or "too_many", status=status, retryable=True)
        if status >= 500:
            return RemoteError(
                detail or "The server has a problem of its own. PULSE will try again later.",
                code=code or "server_error",
                status=status,
                retryable=True,
            )
        return RemoteError(message, code=code, status=status)

    # ------------------------------------------------------------- the calls

    def health(self) -> dict[str, Any]:
        return self.request("GET", "/api/v1/health", timeout=8.0).body or {}

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        birth_year: int,
        guardian_email: str | None,
        device_label: str,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "email": email,
            "password": password,
            "display_name": display_name,
            "birth_year": birth_year,
            "device_label": device_label,
        }
        if guardian_email:
            body["guardian_email"] = guardian_email
        return self.request("POST", "/api/v1/auth/register", body=body).body or {}

    def login(self, *, email: str, password: str, device_label: str) -> dict[str, Any]:
        return self.request(
            "POST",
            "/api/v1/auth/login",
            body={"email": email, "password": password, "device_label": device_label},
        ).body or {}

    def exchange_google(
        self,
        *,
        code: str,
        birth_year: int | None,
        guardian_email: str | None,
        device_label: str,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"code": code, "device_label": device_label}
        if birth_year is not None:
            body["birth_year"] = birth_year
        if guardian_email:
            body["guardian_email"] = guardian_email
        return self.request(
            "POST", "/api/v1/auth/google/exchange", body=body
        ).body or {}

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        return self.request(
            "POST", "/api/v1/auth/refresh", body={"refresh_token": refresh_token}
        ).body or {}

    def logout(self, refresh_token: str) -> None:
        self.request("POST", "/api/v1/auth/logout", body={"refresh_token": refresh_token})

    def me(self, token: str) -> dict[str, Any]:
        return self.request("GET", "/api/v1/auth/me", token=token).body or {}

    def resend_verification(self, token: str) -> dict[str, Any]:
        return self.request(
            "POST", "/api/v1/auth/resend-verification", token=token
        ).body or {}

    def begin_password_reset(self, email: str) -> dict[str, Any]:
        return self.request(
            "POST", "/api/v1/auth/password-reset", body={"email": email}
        ).body or {}

    def close_account(self, token: str, *, password: str, erase: bool) -> dict[str, Any]:
        return self.request(
            "POST",
            "/api/v1/auth/close",
            token=token,
            body={"password": password, "erase_synced_records": erase},
        ).body or {}

    def push(self, token: str, records: list[dict[str, Any]], device_label: str) -> dict[str, Any]:
        return self.request(
            "POST",
            "/api/v1/sync/push",
            token=token,
            body={"records": records, "device_label": device_label},
            timeout=60.0,
        ).body or {}

    def pull(self, token: str, *, since: int, limit: int = 500) -> dict[str, Any]:
        return self.request(
            "GET",
            "/api/v1/sync/pull",
            token=token,
            params={"since": since, "limit": limit},
            timeout=60.0,
        ).body or {}

    def sync_summary(self, token: str) -> dict[str, Any]:
        return self.request("GET", "/api/v1/sync/summary", token=token).body or {}

    def conflicts(self, token: str, *, limit: int = 100) -> dict[str, Any]:
        """The values syncing replaced, which the server kept rather than drop."""
        return self.request(
            "GET",
            "/api/v1/sync/conflicts",
            token=token,
            params={"limit": limit},
        ).body or {}

    def send_events(
        self, events: list[dict[str, Any]], *, client: dict[str, Any], token: str | None
    ) -> dict[str, Any]:
        return self.request(
            "POST",
            "/api/v1/telemetry/events",
            body={"client": client, "events": events},
            token=token,
            timeout=15.0,
        ).body or {}

    def send_feedback(
        self,
        *,
        client: dict[str, Any],
        message: str,
        rating: int | None,
        category: str | None,
        contact: str | None,
        token: str | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"client": client, "message": message}
        if rating is not None:
            body["rating"] = rating
        if category:
            body["category"] = category
        if contact:
            body["contact"] = contact
        return self.request(
            "POST", "/api/v1/telemetry/feedback", body=body, token=token
        ).body or {}

    def forget_install(self, install_id: str) -> dict[str, Any]:
        return self.request(
            "POST", "/api/v1/telemetry/forget", body={"install_id": install_id}
        ).body or {}
