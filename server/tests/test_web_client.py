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


# --------------------------------------------------------------- signing up
#
# The page builds its registration body by hand - there is no schema on the
# browser side - so the field names, the age arithmetic and the password rule
# exist in two places at once. These are what notice when the two drift.


class TestTheSignUpPage:
    def test_the_front_page_offers_a_way_in(self, client: TestClient) -> None:
        page = client.get("/app").text
        assert 'data-go="view-sign-up"' in page
        assert 'id="view-sign-up"' in page

    def test_it_no_longer_says_there_is_no_sign_up(self, client: TestClient) -> None:
        """The page used to send people to the desktop. It no longer has to."""
        assert "There is no sign-up here" not in client.get("/app").text

    @pytest.mark.parametrize(
        "field",
        ["new-name", "new-email", "new-password", "new-birth-year", "new-guardian"],
    )
    def test_it_asks_for_everything_the_server_needs(
        self, client: TestClient, field: str
    ) -> None:
        assert f'id="{field}"' in client.get("/app").text

    def test_the_guardian_field_is_hidden_until_it_is_needed(
        self, client: TestClient
    ) -> None:
        page = client.get("/app").text
        wrap = page.split('id="guardian-wrap"', 1)[1].split(">", 1)[0]
        assert "hidden" in wrap

    def test_there_is_somewhere_to_land_after_registering(
        self, client: TestClient
    ) -> None:
        """Registering signs you in but cannot sync yet, so there has to be a
        view that says so rather than an empty home screen over a 403."""
        page = client.get("/app").text
        assert 'id="view-confirm"' in page
        assert 'id="confirm-resend"' in page
        assert 'id="confirm-again"' in page

    def test_the_password_rule_it_states_is_the_one_enforced(
        self, client: TestClient
    ) -> None:
        import re

        from pulse_server import security

        page = client.get("/app").text
        stated = re.search(r"At least (\d+) characters", page)
        assert stated, "the page no longer states a password length"
        assert int(stated.group(1)) == security.MIN_PASSWORD_LENGTH

    def test_the_ages_are_read_from_the_server_not_written_in(
        self, client: TestClient
    ) -> None:
        """min_age and consent_age are this server's settings. A copy of the
        numbers in the script would be right until somebody changed them."""
        script = client.get("/app/app.js").text
        assert "min_age" in script
        assert "consent_age" in script


class TestTheBodySignUpSends:
    """The exact JSON the form builds, posted to the real endpoint."""

    PASSWORD = "a throwaway test phrase 42"

    def body(self, this_year: int, *, age: int, guardian: str | None = None) -> dict:
        # The server's own arithmetic: year - birth_year - 1.
        sent = {
            "email": "student@school.test",
            "password": self.PASSWORD,
            "display_name": "A Student",
            "birth_year": this_year - age - 1,
            "device_label": "Phone browser",
        }
        if guardian:
            sent["guardian_email"] = guardian
        return sent

    def test_an_adult_account_is_made(
        self, client: TestClient, this_year: int
    ) -> None:
        answer = client.post("/api/v1/auth/register", json=self.body(this_year, age=25))
        assert answer.status_code == 201, answer.text
        made = answer.json()
        assert made["next_step"] == "verify_email"
        assert made["tokens"]["access_token"]
        assert made["account"]["can_sync"] is False

    def test_nothing_syncs_until_the_address_is_confirmed(
        self, client: TestClient, this_year: int
    ) -> None:
        """The whole reason the confirm view exists."""
        made = client.post(
            "/api/v1/auth/register", json=self.body(this_year, age=25)
        ).json()
        token = made["tokens"]["access_token"]
        refused = client.get(
            "/api/v1/sync/pull", headers={"Authorization": f"Bearer {token}"}
        )
        assert refused.status_code == 403
        assert refused.json()["error"] == "email_not_verified"

    def test_a_student_under_the_consent_age_is_asked_for_a_guardian(
        self, client: TestClient, this_year: int, settings: Settings
    ) -> None:
        answer = client.post(
            "/api/v1/auth/register",
            json=self.body(this_year, age=settings.consent_age - 1),
        )
        assert answer.status_code == 422
        assert answer.json()["error"] == "guardian_email_required"

    def test_and_with_one_the_account_is_made(
        self, client: TestClient, this_year: int, settings: Settings
    ) -> None:
        answer = client.post(
            "/api/v1/auth/register",
            json=self.body(
                this_year,
                age=settings.consent_age - 1,
                guardian="a.parent@school.test",
            ),
        )
        assert answer.status_code == 201, answer.text
        assert answer.json()["next_step"] == "guardian_consent"

    def test_too_young_is_refused_outright(
        self, client: TestClient, this_year: int, settings: Settings
    ) -> None:
        answer = client.post(
            "/api/v1/auth/register",
            json=self.body(this_year, age=settings.min_age - 1),
        )
        assert answer.status_code == 403
        assert answer.json()["error"] == "too_young"

    def test_every_key_it_sends_is_one_the_schema_knows(
        self, client: TestClient, this_year: int
    ) -> None:
        """The schema forbids extras, so an invented field is a 422, not a
        field quietly ignored."""
        from pulse_server.schemas import RegisterRequest

        sent = self.body(this_year, age=25, guardian="a.parent@school.test")
        assert set(sent) <= set(RegisterRequest.model_fields)


class TestARefusalThePageCanRead:
    def test_the_schema_s_own_errors_are_not_a_sentence(
        self, client: TestClient
    ) -> None:
        """FastAPI's request validation does not go through the server's error
        handler: its detail is a list of objects, not a string. The script has
        to read both shapes or it shows "[object Object]" to a student who
        mistyped their birth year."""
        answer = client.post(
            "/api/v1/auth/register",
            json={
                "email": "student@school.test",
                "password": "a throwaway test phrase 42",
                "display_name": "A Student",
                "birth_year": 19,
                "device_label": "Phone browser",
            },
        )
        assert answer.status_code == 422
        assert isinstance(answer.json()["detail"], list)

    def test_the_script_handles_that_shape(self, client: TestClient) -> None:
        script = client.get("/app/app.js").text
        assert "Array.isArray(detail)" in script


class TestKeepingTheSignIn:
    """The phone remembers the sign-in when the person asks it to, and only
    then. The choice is a box on each form, ticked by default, and it decides
    whether the sign-in lives in localStorage or sessionStorage."""

    def test_the_sign_in_form_ticks_keep_signed_in_by_default(
        self, client: TestClient
    ) -> None:
        page = client.get("/app/").text
        assert 'id="keep-signed-in" checked' in page

    def test_the_sign_up_form_offers_the_same_choice(self, client: TestClient) -> None:
        page = client.get("/app/").text
        assert 'id="new-keep-signed-in" checked' in page

    def test_the_script_keeps_it_where_the_person_chose(self, client: TestClient) -> None:
        script = client.get("/app/app.js").text
        assert "keepSignedIn($('keep-signed-in').checked)" in script
        assert "keepSignedIn($('new-keep-signed-in').checked)" in script
        assert "window.localStorage" in script
        assert "window.sessionStorage" in script

    def test_signing_out_clears_it_from_both_places(self, client: TestClient) -> None:
        script = client.get("/app/app.js").text
        sign_out = script[script.index("function signOut()"):]
        sign_out = sign_out[: sign_out.index("\n}\n")]
        assert "forgetSignIn()" in sign_out
        assert "store.clear()" not in script
        assert "/api/v1/auth/logout" in script or "'/auth/logout'" in script

    def test_the_page_no_longer_claims_it_forgets_on_close(
        self, client: TestClient
    ) -> None:
        page = client.get("/app/").text.lower()
        assert "until you close the tab" not in page
        assert "stores nothing on this phone" not in page
