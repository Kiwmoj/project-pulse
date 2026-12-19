"""The phone web client the server hands out at /app.

What these defend: the page is reachable, it is only three files, it cannot be
talked into serving a fourth, it carries a policy that forbids inline script,
and it can be switched off. The client's own behaviour - signing in, pulling,
pushing - runs against the same endpoints as the desktop application and is
covered by those tests; nothing here re-tests the API through the page.
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from pulse_server.app import create_app
from pulse_server.config import Settings
from pulse_server.storage import Store
from pulse_server.webapp import FILES, WEB_DIR


class TestItIsServed:
    def test_the_page_is_there(self, client: TestClient) -> None:
        answer = client.get("/app")
        assert answer.status_code == 200
        assert "text/html" in answer.headers["content-type"]
        assert "PULSE" in answer.text

    def test_the_trailing_slash_works_too(self, client: TestClient) -> None:
        """A phone keyboard adds one as readily as it leaves it off."""
        assert client.get("/app/").status_code == 200

    def test_it_asks_for_its_own_script_and_style(self, client: TestClient) -> None:
        page = client.get("/app").text
        assert "/app/app.js" in page
        assert "/app/app.css" in page

    @pytest.mark.parametrize("asset", sorted(FILES))
    def test_each_asset_is_served_as_what_it_is(
        self, client: TestClient, asset: str
    ) -> None:
        answer = client.get(f"/app/{asset}")
        assert answer.status_code == 200
        assert FILES[asset][1].split(";")[0] in answer.headers["content-type"]
        assert answer.text.strip()

    def test_the_files_it_promises_exist(self) -> None:
        """A route that 500s because a file was never shipped is not a route."""
        assert (WEB_DIR / "index.html").is_file()
        for name, _type in FILES.values():
            assert (WEB_DIR / name).is_file()


class TestItServesNothingElse:
    @pytest.mark.parametrize(
        "path",
        [
            "/app/config.py",
            "/app/nothing-here.js",
            "/app/index.html.bak",
            "/app/..%2Fconfig.py",
            "/app/%2e%2e/config.py",
        ],
    )
    def test_anything_not_on_the_list_is_refused(
        self, client: TestClient, path: str
    ) -> None:
        answer = client.get(path)
        assert answer.status_code == 404
        assert "PULSE_SECRET_KEY" not in answer.text

    def test_the_source_beside_it_is_not_reachable(self, client: TestClient) -> None:
        """The client lives inside the server package, so this matters."""
        answer = client.get("/app/app.py")
        assert answer.status_code == 404


class TestThePolicyItCarries:
    def test_the_page_forbids_inline_script(self, client: TestClient) -> None:
        policy = client.get("/app").headers["content-security-policy"]
        assert "script-src 'self'" in policy
        assert "unsafe-inline" not in policy
        assert "unsafe-eval" not in policy

    def test_it_may_only_talk_to_this_server(self, client: TestClient) -> None:
        policy = client.get("/app").headers["content-security-policy"]
        assert "connect-src 'self'" in policy
        assert "default-src 'none'" in policy

    def test_a_form_cannot_post_anywhere(self, client: TestClient) -> None:
        """Every form on the page submits through fetch, so none needs to."""
        assert "form-action 'none'" in client.get("/app").headers[
            "content-security-policy"
        ]

    def test_the_assets_carry_it_as_well(self, client: TestClient) -> None:
        for asset in FILES:
            assert "content-security-policy" in client.get(f"/app/{asset}").headers


class TestItCanBeSwitchedOff:
    def test_off_means_there_is_no_page(
        self, store: Store, settings: Settings
    ) -> None:
        quiet = dataclasses.replace(settings, serve_web_app=False)
        with TestClient(create_app(quiet, store=store)) as client:
            assert client.get("/app").status_code == 404
            assert client.get("/app/app.js").status_code == 404

    def test_but_the_api_is_untouched(self, store: Store, settings: Settings) -> None:
        quiet = dataclasses.replace(settings, serve_web_app=False)
        with TestClient(create_app(quiet, store=store)) as client:
            assert client.get("/api/v1/health").status_code == 200

    def test_on_is_the_default(self, settings: Settings) -> None:
        assert settings.serve_web_app is True


class TestOnADeployedServer:
    """The configuration a real deploy runs under, not the test default.

    Everything else here runs with PULSE_DEV_MODE on, which relaxes checks
    the deployed server enforces. The page has to be served under the strict
    one too, or it would work on a laptop and 404 in production.
    """

    def deployed(self, settings: Settings) -> Settings:
        # SMTP is part of what "deployed" means, not decoration. Without it
        # build_mailer raises at startup and the server never serves anything
        # - deliberately, because a server that cannot send a confirmation
        # link accepts registrations that can never be completed.
        return dataclasses.replace(
            settings,
            dev_mode=False,
            base_url="https://pulse.example.com",
            mail_dir=None,
            smtp_host="smtp.example.com",
            smtp_sender="pulse@example.com",
        )

    def test_a_deployment_with_no_email_does_not_start_at_all(
        self, store: Store, settings: Settings
    ) -> None:
        """Worth pinning: it is the first thing a first deploy gets wrong."""
        no_email = dataclasses.replace(
            dataclasses.replace(self.deployed(settings), smtp_host=None),
            smtp_sender=None,
        )
        with pytest.raises(RuntimeError, match="cannot send"):
            create_app(no_email, store=store)

    def test_the_page_is_served(self, store: Store, settings: Settings) -> None:
        with TestClient(create_app(self.deployed(settings), store=store)) as client:
            assert client.get("/app").status_code == 200
            assert client.get("/app/app.js").status_code == 200

    def test_and_still_forbids_inline_script(
        self, store: Store, settings: Settings
    ) -> None:
        with TestClient(create_app(self.deployed(settings), store=store)) as client:
            policy = client.get("/app").headers["content-security-policy"]
            assert "unsafe-inline" not in policy

    def test_it_is_sent_over_https_only(
        self, store: Store, settings: Settings
    ) -> None:
        """The server's own transport header reaches the page as well."""
        with TestClient(create_app(self.deployed(settings), store=store)) as client:
            answer = client.get("/app")
            assert "strict-transport-security" in answer.headers


class TestThePageIsNotAWayIn:
    def test_reading_the_page_needs_no_account(self, client: TestClient) -> None:
        """It is a sign-in form; refusing to show one would be a riddle."""
        assert client.get("/app").status_code == 200

    def test_but_the_records_behind_it_still_do(self, client: TestClient) -> None:
        assert client.get("/api/v1/sync/pull").status_code == 401
        assert client.post("/api/v1/sync/push", json={"records": []}).status_code == 401
