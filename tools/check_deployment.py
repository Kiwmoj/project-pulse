"""Check a deployed PULSE server from the outside.

Run this against a server you have just put up, before you tell anybody it
exists:

    python tools/check_deployment.py https://pulse.example.com

It asks the questions a student's computer will ask, plus the ones that are
easy to get wrong and quiet when you do: a server still in development mode,
an interactive API browser left open to the world, a missing email
configuration that will strand every account at the confirmation step.

Nothing here writes to the server. It creates no account and sends no mail.
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

TIMEOUT = 15.0


@dataclass
class Result:
    passed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def ok(self, message: str) -> None:
        self.passed.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def fail(self, message: str) -> None:
        self.failures.append(message)


def fetch(url: str, *, headers: dict[str, str] | None = None):
    request = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            body = answer.read()
            payload = None
            if body:
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError:
                    payload = None
            return answer.status, payload, dict(answer.headers)
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            payload = json.loads(body) if body else None
        except json.JSONDecodeError:
            payload = None
        return error.code, payload, dict(error.headers)


def check(base: str, admin_token: str | None, *, fetcher=fetch) -> Result:
    """Ask a deployed server the questions that matter.

    ``fetcher`` exists so the checks can be tested without a server: the tests
    hand it canned answers and assert that a development-mode deployment, or
    one with no email, is reported as a problem rather than passing quietly.
    """
    result = Result()
    base = base.rstrip("/")
    parsed = urllib.parse.urlparse(base)
    local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}

    # ------------------------------------------------------------- transport
    if parsed.scheme == "https":
        result.ok("Served over HTTPS.")
    elif local:
        result.warn("Plain HTTP, but this is localhost, so that is expected.")
    else:
        result.fail(
            "Served over plain HTTP. Passwords and password-reset links "
            "travel over this. Put it behind HTTPS before anybody signs in."
        )

    # ------------------------------------------------------------- is it us
    try:
        status, health, headers = fetcher(f"{base}/api/v1/health")
    except (urllib.error.URLError, socket.timeout, ssl.SSLError) as error:
        result.fail(f"Could not reach {base}: {getattr(error, 'reason', error)}")
        return result

    if status != 200 or not isinstance(health, dict) or health.get("status") != "ok":
        result.fail(
            f"{base}/api/v1/health answered {status}. That is not a PULSE "
            "server, or it is not healthy."
        )
        return result
    result.ok(f"PULSE server {health.get('version')} answering.")

    # ------------------------------------------------------------ the rules
    min_age = health.get("min_age")
    consent_age = health.get("consent_age")
    if min_age is not None and min_age >= 13:
        result.ok(f"Registration refused under {min_age}; guardian approval under {consent_age}.")
    else:
        result.fail(f"Minimum age is {min_age}, which should not be possible.")

    if health.get("can_send_email"):
        result.ok("Email is configured.")
    else:
        result.fail(
            "No email configured. Every account will stop at the "
            "confirmation step and no guardian can approve anything. Set "
            "PULSE_SMTP_HOST and PULSE_SMTP_SENDER."
        )

    if health.get("registration_open"):
        result.ok("Accepting new accounts.")
    else:
        result.warn("Not accepting new accounts (PULSE_REGISTRATION_OPEN=0).")

    if not health.get("accepts_telemetry", True):
        result.warn("Usage reports are refused (PULSE_ACCEPT_TELEMETRY=0).")

    # ------------------------------------------------------- left-open doors
    docs_status, _, _ = fetcher(f"{base}/docs")
    if docs_status == 200:
        result.fail(
            "/docs is open to the world, which means the server is running in "
            "development mode. Unset PULSE_DEV_MODE."
        )
    else:
        result.ok("The interactive API browser is not exposed.")

    dev_status, _, _ = fetcher(f"{base}/dev/links")
    if dev_status == 200:
        result.fail(
            "/dev/links is open, so anybody can read the confirmation and "
            "guardian-consent links this server issues and take over any "
            "account. Unset PULSE_DEV_MODE immediately."
        )
    else:
        result.ok("Email links are not readable over HTTP.")

    # -------------------------------------------------------------- headers
    wanted = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
    }
    lowered = {k.lower(): v for k, v in headers.items()}
    missing = [name for name, value in wanted.items() if lowered.get(name) != value]
    if missing:
        result.warn(f"Missing or unexpected security headers: {', '.join(missing)}.")
    else:
        result.ok("Security headers set.")

    if parsed.scheme == "https" and "strict-transport-security" not in lowered:
        result.warn("No Strict-Transport-Security header.")

    # ------------------------------------------------------- the phone page
    app_status, _, app_headers = fetcher(f"{base}/app")
    if app_status == 200:
        policy = {k.lower(): v for k, v in app_headers.items()}.get(
            "content-security-policy", ""
        )
        if not policy:
            result.warn(
                "The phone page at /app is served with no Content-Security-"
                "Policy. It should have one."
            )
        elif "unsafe-inline" in policy or "unsafe-eval" in policy:
            result.fail(
                "The phone page at /app allows inline script. Anything "
                "injected into that page runs with a signed-in student's "
                "token."
            )
        else:
            result.ok("The phone page is served at /app, with a strict policy.")
    elif app_status == 404:
        result.warn(
            "No phone page at /app (PULSE_WEB_APP=0). Students can still use "
            "the desktop application."
        )
    else:
        result.warn(f"/app answered {app_status}; expected a page or a 404.")

    # ---------------------------------------------- the links must not act
    page_status, _, _ = fetcher(f"{base}/guardian-consent?token=not-a-real-token")
    if page_status == 200:
        result.ok("The guardian-consent link opens a page rather than acting.")
    else:
        result.warn(f"/guardian-consent answered {page_status}; expected a page.")

    # ---------------------------------------------------------------- admin
    if admin_token:
        status, digest, _ = fetcher(
            f"{base}/api/v1/admin/digest?days=1", headers={"X-Admin-Token": admin_token}
        )
        if status == 200 and isinstance(digest, dict):
            result.ok(
                f"Digest readable: {digest.get('installs_seen', 0)} install(s) "
                f"seen, {digest.get('feedback_waiting', 0)} message(s) waiting."
            )
        elif status == 503:
            result.warn("No PULSE_ADMIN_TOKEN set on the server, so there is no digest.")
        else:
            result.fail(f"The admin token was refused ({status}).")
    else:
        status, _, _ = fetcher(f"{base}/api/v1/admin/digest")
        if status == 200:
            result.fail(
                "The digest is readable with no token at all. Set "
                "PULSE_ADMIN_TOKEN."
            )
        else:
            result.ok("The digest needs a token.")

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="The server's address, e.g. https://pulse.example.com")
    parser.add_argument(
        "--admin-token",
        default=None,
        help="PULSE_ADMIN_TOKEN, to check the digest is readable with it.",
    )
    args = parser.parse_args(argv)

    print(f"Checking {args.url}\n")
    result = check(args.url, args.admin_token)

    for line in result.passed:
        print(f"  ok       {line}")
    for line in result.warnings:
        print(f"  note     {line}")
    for line in result.failures:
        print(f"  PROBLEM  {line}")

    print()
    if result.failures:
        print(
            f"{len(result.failures)} problem(s) to fix before students use this."
        )
        return 1
    if result.warnings:
        print(f"Usable. {len(result.warnings)} thing(s) worth knowing about.")
        return 0
    print("Everything checked out.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
