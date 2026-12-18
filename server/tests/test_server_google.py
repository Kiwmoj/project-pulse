"""Signing in with Google.

Two things carry most of the weight here.

The redirect guard. The server hands a sign-in code back to an address given
in the link that started the flow. If that address is not checked, the server
is an open redirect that delivers somebody's sign-in to whoever wrote the URL.
Only a listener on the machine running PULSE is legitimate, and that is always
loopback.

And the age. Google will not tell anybody how old its users are, so a new
account arriving this way is still asked for a birth year and still waits for
a guardian under the consent age. Google confirming an email address says
nothing whatever about the age of the person holding it.
"""

from __future__ import annotations

import pytest

from pulse_server import google_auth
from pulse_server.app import _is_loopback_redirect
from pulse_server.config import ConfigError, generate_secret, load_settings
from pulse_server.errors import ApiError
from pulse_server.google_auth import GoogleIdentity

API = "/api/v1"
PRODUCTION = {
    "PULSE_SECRET_KEY": generate_secret(),
    "PULSE_BASE_URL": "https://pulse.example.com",
    "PULSE_SERVER_DATA": "/data",
}


class TestTheRedirectGuard:
    @pytest.mark.parametrize(
        "target",
        [
            "http://127.0.0.1:53110/done",
            "http://localhost:51000/done",
            "http://[::1]:8080/done",
        ],
    )
    def test_a_listener_on_this_machine_is_allowed(self, target):
        assert _is_loopback_redirect(target) is True

    @pytest.mark.parametrize(
        "target",
        [
            "https://evil.example.com/steal",
            # Begins with a loopback address but is not one.
            "http://127.0.0.1.evil.example.com/steal",
            "http://localhost.evil.example.com/steal",
            # Somebody else's machine on the network is not this machine.
            "http://192.168.1.50:8000/done",
            "//evil.example.com",
            "",
        ],
    )
    def test_anywhere_else_is_refused(self, target):
        assert _is_loopback_redirect(target) is False, (
            "the server would hand a sign-in code to this address"
        )


class TestConfiguration:
    def test_half_a_configuration_is_refused(self):
        """The button would appear and then fail, after Google had the password."""
        with pytest.raises(ConfigError, match="half configured"):
            load_settings(environ={**PRODUCTION, "PULSE_GOOGLE_CLIENT_ID": "x"})
        with pytest.raises(ConfigError, match="half configured"):
            load_settings(environ={**PRODUCTION, "PULSE_GOOGLE_CLIENT_SECRET": "x"})

    def test_neither_is_fine_and_means_off(self):
        settings = load_settings(environ=dict(PRODUCTION))
        assert settings.google_sign_in_ready is False

    def test_both_turns_it_on(self):
        settings = load_settings(
            environ={
                **PRODUCTION,
                "PULSE_GOOGLE_CLIENT_ID": "x.apps.googleusercontent.com",
                "PULSE_GOOGLE_CLIENT_SECRET": "shh",
            }
        )
        assert settings.google_sign_in_ready is True
        assert settings.google_redirect_uri == (
            "https://pulse.example.com/auth/google/callback"
        )

    def test_the_health_endpoint_says_whether_it_is_on(self, client):
        assert client.get(f"{API}/health").json()["google_sign_in"] is False


class TestWhatIsAskedOfGoogle:
    def test_identity_only(self):
        """A sign-in button that wants to read your mail teaches bad habits."""
        assert set(google_auth.SCOPES.split()) == {"openid", "email", "profile"}

    def test_it_forces_an_account_choice(self):
        """On a shared school computer the last student is often still signed in."""
        import urllib.parse

        url = google_auth.authorisation_url(
            client_id="x", redirect_uri="https://pulse.example.com/cb", state="s"
        )
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        assert query["prompt"] == ["select_account"]


class TestTheIdentityItself:
    def test_an_unverified_google_address_is_refused(self):
        """Google itself does not vouch for it, so neither can we."""
        identity = GoogleIdentity(
            subject="1", email="sam@gmail.com", email_verified=False, display_name="Sam"
        )
        assert identity.usable is False

    def test_a_verified_one_is_usable(self):
        identity = GoogleIdentity(
            subject="1", email="sam@gmail.com", email_verified=True, display_name="Sam"
        )
        assert identity.usable is True


class TestItStillAsksTheAge:
    """Google will never say. The question does not go away because it is asked."""

    def test_a_new_account_needs_a_birth_year(self, accounts, store):
        from pulse_server.errors import ValidationFailed

        store.execute(
            """
            INSERT INTO google_sign_ins (state, redirect_uri, code, email,
                                         display_name, needs_profile)
            VALUES ('s', 'http://127.0.0.1:1/done', 'c', 'new@gmail.com', 'New', 1)
            """
        )
        # The endpoint refuses without one; the account path refuses too.
        with pytest.raises(ValidationFailed):
            accounts.create_from_google(
                email="new@gmail.com", display_name="New", birth_year=3000
            )

    def test_too_young_is_still_refused(self, accounts, this_year):
        with pytest.raises(ApiError) as caught:
            accounts.create_from_google(
                email="kid@gmail.com", display_name="Kid", birth_year=this_year - 10
            )
        assert caught.value.code == "too_young"

    def test_a_guardian_is_still_required(self, accounts, this_year):
        with pytest.raises(ApiError) as caught:
            accounts.create_from_google(
                email="teen@gmail.com", display_name="Teen", birth_year=this_year - 14
            )
        assert caught.value.code == "guardian_email_required"

    def test_an_approved_under_age_account_still_waits(self, accounts, this_year):
        result = accounts.create_from_google(
            email="teen@gmail.com",
            display_name="Teen",
            birth_year=this_year - 14,
            guardian_email="mum@home.test",
        )
        assert result.consent is not None
        assert result.account.guardian_consent_at is None


class TestWhatGoogleDoesSaveYou:
    def test_no_confirmation_email_is_sent(self, accounts, this_year):
        """Google already checked the address. Asking again is noise."""
        result = accounts.create_from_google(
            email="sam@gmail.com", display_name="Sam", birth_year=this_year - 18
        )
        assert result.verification is None
        assert result.account.email_verified is True

    def test_an_existing_account_gets_its_address_confirmed(self, accounts, this_year):
        from pulse_server.accounts import Accounts

        made = accounts.register(
            email="sam@school.test",
            password="a long enough pass phrase",
            display_name="Sam",
            birth_year=this_year - 18,
        )
        assert made.account.email_verified is False
        adopted = accounts.adopt_google_account(made.account)
        assert adopted.email_verified is True


class TestThePasswordThatIsNotThere:
    def test_a_google_account_cannot_be_signed_in_to_with_a_password(
        self, accounts, this_year
    ):
        from pulse_server.errors import SignInFailed

        accounts.create_from_google(
            email="sam@gmail.com", display_name="Sam", birth_year=this_year - 18
        )
        with pytest.raises(SignInFailed):
            accounts.authenticate(email="sam@gmail.com", password="")
        with pytest.raises(SignInFailed):
            accounts.authenticate(email="sam@gmail.com", password="password")

    def test_but_a_reset_still_works(self, accounts, this_year):
        """So somebody can move off Google later without losing the account."""
        accounts.create_from_google(
            email="sam@gmail.com", display_name="Sam", birth_year=this_year - 18
        )
        link = accounts.begin_password_reset("sam@gmail.com")
        assert link is not None
        accounts.complete_password_reset(link.token, "a brand new pass phrase")
        assert accounts.authenticate(
            email="sam@gmail.com", password="a brand new pass phrase"
        )
