"""The configuration refuses to describe an unsafe server."""

from __future__ import annotations

import pytest

from pulse_server.config import (
    DEV_SECRET,
    ConfigError,
    generate_secret,
    load_settings,
)

# A production environment that is actually complete. PULSE_SERVER_DATA is
# part of that: without somewhere durable to write, the server refuses to
# start rather than putting accounts on a disk the host replaces on deploy.
GOOD = {
    "PULSE_SECRET_KEY": generate_secret(),
    "PULSE_BASE_URL": "https://pulse.test",
    "PULSE_SERVER_DATA": "/data",
}


def test_development_needs_nothing():
    settings = load_settings(environ={"PULSE_DEV_MODE": "1"})
    assert settings.dev_mode
    assert settings.secret_key == DEV_SECRET


def test_production_is_usable_when_told_the_truth():
    settings = load_settings(environ=dict(GOOD))
    assert not settings.dev_mode
    assert settings.base_url == "https://pulse.test"


def test_a_missing_signing_key_stops_the_server():
    with pytest.raises(ConfigError, match="PULSE_SECRET_KEY"):
        load_settings(
            environ={"PULSE_BASE_URL": "https://pulse.test", "PULSE_SERVER_DATA": "/data"}
        )


def test_the_development_key_is_refused_in_production():
    with pytest.raises(ConfigError, match="placeholder"):
        load_settings(
            environ={
                "PULSE_SECRET_KEY": DEV_SECRET,
                "PULSE_BASE_URL": "https://pulse.test",
                "PULSE_SERVER_DATA": "/data",
            }
        )


def test_a_short_signing_key_is_refused():
    with pytest.raises(ConfigError, match="characters"):
        load_settings(
            environ={
                "PULSE_SECRET_KEY": "tooshort",
                "PULSE_BASE_URL": "https://p.test",
                "PULSE_SERVER_DATA": "/data",
            }
        )


def test_plain_http_is_refused_in_production():
    with pytest.raises(ConfigError, match="https"):
        load_settings(environ={**GOOD, "PULSE_BASE_URL": "http://pulse.test"})


def test_the_minimum_age_cannot_be_lowered_past_thirteen():
    with pytest.raises(ConfigError, match="parental consent"):
        load_settings(environ={**GOOD, "PULSE_MIN_AGE": "8"})


def test_consent_age_below_minimum_age_is_refused():
    with pytest.raises(ConfigError, match="below"):
        load_settings(environ={**GOOD, "PULSE_MIN_AGE": "16", "PULSE_CONSENT_AGE": "13"})


def test_a_non_numeric_setting_is_reported_not_ignored():
    with pytest.raises(ConfigError, match="whole number"):
        load_settings(environ={**GOOD, "PULSE_ACCESS_MINUTES": "quarter of an hour"})


def test_loading_settings_does_not_leave_the_environment_changed(monkeypatch):
    monkeypatch.setenv("PULSE_BASE_URL", "https://left-alone.test")
    load_settings(environ={"PULSE_DEV_MODE": "1"})
    import os

    assert os.environ["PULSE_BASE_URL"] == "https://left-alone.test"


def test_generated_secrets_are_long_and_unique():
    first, second = generate_secret(), generate_secret()
    assert first != second
    assert len(first) >= 32


class TestLoopbackIsAllowedWithoutHttps:
    """A server on your own machine is the one honest exception.

    Traffic to 127.0.0.1 never reaches a network, so there is nothing between
    the two ends to intercept and insisting on a certificate buys nothing. It
    is also the only way to run a real, non-development server for yourself
    without owning a domain - which matters, because the alternative is
    telling somebody to use development mode, where the signing key is a
    published constant and the emailed confirmation links are readable over
    HTTP.
    """

    @pytest.mark.parametrize(
        "url",
        [
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "http://localhost",
            "http://[::1]:8000",
        ],
    )
    def test_loopback_is_allowed(self, url):
        settings = load_settings(environ={**GOOD, "PULSE_BASE_URL": url})
        assert settings.base_url == url
        assert settings.dev_mode is False

    @pytest.mark.parametrize(
        "url",
        [
            # Begins with a loopback address but is not one. Matching on the
            # string rather than the parsed hostname would let this through.
            "http://127.0.0.1.example.com",
            "http://localhost.example.com",
            # A LAN address is not loopback: that traffic crosses a network
            # somebody else may be on, which is exactly the case where a
            # password in clear text matters.
            "http://192.168.1.50:8000",
            "http://10.0.0.5",
            "http://pulse.example.com",
        ],
    )
    def test_everything_else_still_needs_https(self, url):
        with pytest.raises(ConfigError, match="https"):
            load_settings(environ={**GOOD, "PULSE_BASE_URL": url})

    def test_the_refusal_explains_the_exception(self):
        with pytest.raises(ConfigError, match="loopback"):
            load_settings(environ={**GOOD, "PULSE_BASE_URL": "http://pulse.example.com"})
