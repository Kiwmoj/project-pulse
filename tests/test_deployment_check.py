"""The deployment checker has to report problems, not reassure.

A tool that prints "ok" at a server running in development mode is worse than
no tool: it is the reassurance that stops somebody looking. These tests hand
it canned answers and assert it says so.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parent.parent / "tools" / "check_deployment.py"
_spec = importlib.util.spec_from_file_location("check_deployment", MODULE)
check_deployment = importlib.util.module_from_spec(_spec)
sys.modules["check_deployment"] = check_deployment
assert _spec.loader is not None
_spec.loader.exec_module(check_deployment)

HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "strict-transport-security": "max-age=31536000; includeSubDomains",
}

HEALTHY = {
    "status": "ok",
    "version": "1.0.0",
    "min_age": 13,
    "consent_age": 16,
    "can_send_email": True,
    "registration_open": True,
    "accepts_telemetry": True,
}


STRICT_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; form-action 'none'"
)


def server(
    *, health=None, docs=404, dev=404, digest=403, consent=200, response_headers=None,
    app=200, app_csp=STRICT_CSP,
):
    """A fake server that answers however the test needs it to."""

    def fetch(url, headers=None):
        # `headers` is what the checker sends; response_headers is what this
        # fake sends back. Naming both of them headers made the override
        # silently do nothing.
        sent_back = HEADERS if response_headers is None else response_headers
        if "/api/v1/health" in url:
            return 200, {**HEALTHY, **(health or {})}, dict(sent_back)
        if "/docs" in url:
            return docs, None, {}
        if "/dev/links" in url:
            return dev, None, {}
        if "/admin/digest" in url:
            return digest, {"installs_seen": 2, "feedback_waiting": 1}, {}
        if "/guardian-consent" in url:
            return consent, None, {}
        if url.endswith("/app"):
            return app, None, (
                {"Content-Security-Policy": app_csp} if app_csp else {}
            )
        return 404, None, {}

    return fetch


def run(url="https://pulse.example.com", token=None, **kwargs):
    return check_deployment.check(url, token, fetcher=server(**kwargs))


class TestItPasses:
    def test_a_properly_configured_server(self):
        result = run()
        assert result.failures == []

    def test_it_reads_the_digest_when_given_the_token(self):
        result = run(token="a-token", digest=200)
        assert any("Digest readable" in line for line in result.passed)


class TestItCatchesTheQuietOnes:
    def test_development_mode_leaves_the_api_browser_open(self):
        result = run(docs=200)
        assert any("development mode" in line for line in result.failures)

    def test_exposed_email_links_are_an_account_takeover(self):
        result = run(dev=200)
        assert any("take over any account" in line for line in result.failures)

    def test_no_email_strands_every_account(self):
        result = run(health={"can_send_email": False})
        assert any("stop at the confirmation step" in line for line in result.failures)

    def test_plain_http_in_public_is_refused(self):
        result = run(url="http://pulse.example.com")
        assert any("plain HTTP" in line for line in result.failures)

    def test_plain_http_on_localhost_is_only_a_note(self):
        result = run(url="http://127.0.0.1:8000")
        assert result.failures == []
        assert any("localhost" in line for line in result.warnings)

    def test_a_digest_readable_with_no_token_is_a_problem(self):
        result = run(digest=200)
        assert any("no token at all" in line for line in result.failures)

    def test_missing_security_headers_are_noted(self):
        result = run(response_headers={})
        assert any("security headers" in line for line in result.warnings)

    def test_closed_registration_is_a_note_not_a_failure(self):
        result = run(health={"registration_open": False})
        assert result.failures == []
        assert any("new accounts" in line for line in result.warnings)


class TestExitCode:
    def test_a_problem_exits_non_zero(self, monkeypatch, capsys):
        monkeypatch.setattr(
            check_deployment, "check", lambda *a, **k: check_deployment.Result(failures=["bad"])
        )
        assert check_deployment.main(["https://pulse.example.com"]) == 1

    def test_a_clean_server_exits_zero(self, monkeypatch):
        monkeypatch.setattr(
            check_deployment, "check", lambda *a, **k: check_deployment.Result(passed=["fine"])
        )
        assert check_deployment.main(["https://pulse.example.com"]) == 0


class TestThePhonePage:
    """Served, strict, or honestly absent - but never quietly wrong."""

    def test_a_strict_page_passes(self):
        assert any("phone page" in line for line in run().passed)

    def test_no_page_is_a_note_not_a_failure(self):
        """PULSE_WEB_APP=0 is a choice, not a mistake."""
        result = run(app=404)
        assert not result.failures
        assert any("/app" in line for line in result.warnings)

    def test_inline_script_on_it_is_a_failure(self):
        """That page holds a signed-in student's token."""
        result = run(app_csp="default-src 'self'; script-src 'self' 'unsafe-inline'")
        assert any("inline script" in line for line in result.failures)

    def test_no_policy_at_all_is_noted(self):
        result = run(app_csp="")
        assert any("no Content-Security-Policy" in line for line in result.warnings)

    def test_anything_else_is_noted(self):
        result = run(app=500)
        assert any("/app answered 500" in line for line in result.warnings)
