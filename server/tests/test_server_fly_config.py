"""The Fly.io configuration has to agree with the Dockerfile and the server.

Lives with the server's tests, not the desktop application's, and that is not
filing: it reads pulse_server.app to find the API prefix, which imports
FastAPI. In tests/ it passed on a machine with every dependency installed and
failed on a runner that had only installed the desktop ones - a desktop test
quietly depending on the server's package.

None of this can be caught by running the application: a mount destination
that does not match PULSE_SERVER_DATA, or an internal port that does not match
the one the server listens on, produces a deployment that builds, starts, and
is simply unreachable or silently writing to the wrong place. These are the
checks `fly config validate` cannot make, because they are about whether three
files agree with each other.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
FLY_TOML = SERVER / "fly.toml"
DOCKERFILE = SERVER / "Dockerfile"


@pytest.fixture(scope="module")
def fly() -> dict:
    with FLY_TOML.open("rb") as handle:
        return tomllib.load(handle)


@pytest.fixture(scope="module")
def dockerfile() -> str:
    return DOCKERFILE.read_text(encoding="utf-8")


class TestBuildContext:
    def test_fly_toml_sits_beside_the_dockerfile(self):
        """Fly builds with the fly.toml directory as the Docker context.

        Put fly.toml anywhere else and the build fails on the first COPY,
        complaining about a file that is plainly right there.
        """
        assert FLY_TOML.parent == DOCKERFILE.parent

    def test_the_dockerfile_path_is_local(self, fly):
        path = fly["build"]["dockerfile"]
        assert ".." not in path, (
            f"build.dockerfile is {path!r}. A path leaving the build context "
            "means the context is not where the Dockerfile expects."
        )
        assert (FLY_TOML.parent / path).is_file()

    def test_everything_the_dockerfile_copies_is_in_the_context(self, dockerfile):
        context = FLY_TOML.parent
        for line in dockerfile.splitlines():
            if not line.startswith("COPY "):
                continue
            source = line.split()[1]
            assert (context / source).exists(), (
                f"The Dockerfile copies {source!r}, which is not in the build "
                f"context ({context.name}/)."
            )


class TestTheyAgreeWithEachOther:
    def test_the_volume_is_mounted_where_the_database_goes(self, fly):
        destination = fly["mounts"][0]["destination"]
        assert fly["env"]["PULSE_SERVER_DATA"] == destination, (
            "The volume is mounted somewhere other than PULSE_SERVER_DATA, so "
            "the database would be written to the container's own filesystem "
            "and lost on the next deploy."
        )

    def test_the_mount_is_not_a_directory_the_server_refuses(self, fly):
        from pulse_server.config import EPHEMERAL_HINTS

        destination = fly["mounts"][0]["destination"]
        assert not any(
            destination == hint or destination.startswith(hint + "/")
            for hint in EPHEMERAL_HINTS
        )

    def test_the_proxy_reaches_the_port_the_server_listens_on(self, fly):
        assert int(fly["env"]["PULSE_PORT"]) == fly["http_service"]["internal_port"], (
            "Fly would route to a port nothing is listening on. The deploy "
            "succeeds and the service is unreachable."
        )

    def test_the_container_binds_every_interface(self, fly):
        assert fly["env"]["PULSE_HOST"] == "0.0.0.0", (
            "Binding loopback inside a container makes it unreachable from "
            "outside with no error logged anywhere."
        )

    def test_the_dockerfile_exposes_that_port(self, fly, dockerfile):
        assert f"EXPOSE {fly['http_service']['internal_port']}" in dockerfile


class TestThingsThatWouldBiteLater:
    def test_https_is_forced(self, fly):
        assert fly["http_service"]["force_https"] is True

    def test_it_does_not_scale_to_zero(self, fly):
        """A stopped machine holds the only copy of the write-ahead log."""
        assert fly["http_service"]["auto_stop_machines"] is False
        assert fly["http_service"]["min_machines_running"] >= 1

    def test_the_proxy_header_is_trusted_because_fly_sets_it(self, fly):
        assert fly["env"]["PULSE_BEHIND_PROXY"] == "1"

    def test_the_health_check_points_at_a_real_endpoint(self, fly):
        from pulse_server.app import API

        path = fly["http_service"]["checks"][0]["path"]
        assert path == f"{API}/health"

    def test_no_secret_is_committed_in_the_configuration(self, fly):
        """Secrets go through `fly secrets`. This file is in a public repo."""
        forbidden = {
            "PULSE_SECRET_KEY",
            "PULSE_ADMIN_TOKEN",
            "PULSE_SMTP_PASSWORD",
            "PULSE_SMTP_USER",
        }
        assert not (forbidden & set(fly["env"])), (
            f"{forbidden & set(fly['env'])} is set in fly.toml, which is "
            "committed. Use `fly secrets set` instead."
        )

    def test_only_one_machine(self, fly):
        """The rate limiter counts in memory and the database is one file."""
        assert len(fly.get("vm", [])) == 1
