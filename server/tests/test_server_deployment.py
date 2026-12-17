"""The checks that stop a deploy from quietly losing everybody's account.

Most hosting free tiers no longer give a persistent disk. A container's
filesystem is replaced on every deploy, restart and wake from idle, so a
SQLite database written there is not storage - it is a cache that happens to
hold people's accounts, and when it vanishes nothing says so. The server
refuses rather than letting that be discovered by a student who cannot sign
in.
"""

from __future__ import annotations

import pytest

from pulse_server.config import EPHEMERAL_HINTS, ConfigError, generate_secret, load_settings

PRODUCTION = {
    "PULSE_SECRET_KEY": generate_secret(),
    "PULSE_BASE_URL": "https://pulse.example.com",
}


class TestEphemeralStorage:
    def test_production_needs_somewhere_durable(self):
        with pytest.raises(ConfigError, match="PULSE_SERVER_DATA"):
            load_settings(environ=dict(PRODUCTION))

    def test_the_refusal_explains_what_would_happen(self):
        with pytest.raises(ConfigError) as caught:
            load_settings(environ=dict(PRODUCTION))
        message = str(caught.value)
        assert "every account on this server would disappear" in message
        assert "PULSE_SERVER_DATA=/data" in message

    @pytest.mark.parametrize("folder", sorted(EPHEMERAL_HINTS))
    def test_a_container_directory_is_refused(self, folder):
        with pytest.raises(ConfigError, match="replace"):
            load_settings(environ={**PRODUCTION, "PULSE_SERVER_DATA": folder})

    def test_a_subdirectory_of_one_is_refused_too(self):
        with pytest.raises(ConfigError):
            load_settings(environ={**PRODUCTION, "PULSE_SERVER_DATA": "/app/var/data"})

    def test_a_mounted_volume_is_accepted(self):
        settings = load_settings(environ={**PRODUCTION, "PULSE_SERVER_DATA": "/data"})
        assert settings.database_path.as_posix() == "/data/pulse-server.db"

    def test_a_directory_merely_named_like_one_is_not_refused(self):
        """/application is not /app; matching has to be on path segments."""
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_SERVER_DATA": "/applications/pulse"}
        )
        assert settings.database_path.as_posix() == "/applications/pulse/pulse-server.db"

    def test_it_can_be_overridden_on_purpose(self):
        """A throwaway demo is a legitimate thing to want, said out loud."""
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_ALLOW_EPHEMERAL": "1"}
        )
        assert settings.allow_ephemeral_storage is True

    def test_development_is_left_alone(self):
        settings = load_settings(environ={"PULSE_DEV_MODE": "1"})
        assert settings.database_path.name == "pulse-server.db"


class TestListening:
    def test_it_takes_the_port_the_host_gives_it(self):
        """Nearly every host injects PORT and ignores anything else."""
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_SERVER_DATA": "/data", "PORT": "8080"}
        )
        assert settings.port == 8080

    def test_pulse_port_is_the_fallback(self):
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_SERVER_DATA": "/data", "PULSE_PORT": "9000"}
        )
        assert settings.port == 9000

    def test_port_wins_over_pulse_port(self):
        settings = load_settings(
            environ={
                **PRODUCTION,
                "PULSE_SERVER_DATA": "/data",
                "PORT": "8080",
                "PULSE_PORT": "9000",
            }
        )
        assert settings.port == 8080

    def test_it_binds_loopback_unless_told_otherwise(self):
        """Binding every interface by accident is how a laptop gets exposed."""
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_SERVER_DATA": "/data"}
        )
        assert settings.host == "127.0.0.1"

    def test_a_container_can_ask_for_every_interface(self):
        settings = load_settings(
            environ={
                **PRODUCTION,
                "PULSE_SERVER_DATA": "/data",
                "PULSE_HOST": "0.0.0.0",
            }
        )
        assert settings.host == "0.0.0.0"

    def test_the_proxy_header_is_not_believed_by_default(self):
        """Anyone can send X-Forwarded-For; only a real proxy makes it true."""
        settings = load_settings(
            environ={**PRODUCTION, "PULSE_SERVER_DATA": "/data"}
        )
        assert settings.behind_proxy is False

    def test_a_deployment_can_say_a_proxy_is_there(self):
        settings = load_settings(
            environ={
                **PRODUCTION,
                "PULSE_SERVER_DATA": "/data",
                "PULSE_BEHIND_PROXY": "1",
            }
        )
        assert settings.behind_proxy is True
