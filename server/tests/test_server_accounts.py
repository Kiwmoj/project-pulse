"""Registering, the age rules, signing in, sessions and the email links."""

from __future__ import annotations

import pytest

from pulse_server.accounts import MAX_FAILURES, Accounts
from pulse_server.errors import (
    ConsentRequired,
    Forbidden,
    NotAuthenticated,
    SignInFailed,
    TooManyAttempts,
    ValidationFailed,
)

STRONG_PASSWORD = "a long enough pass phrase"


def enrol(accounts: Accounts, year: int, *, age: int = 17, email="sam@school.test", **extra):
    return accounts.register(
        email=email,
        password=STRONG_PASSWORD,
        display_name="Sam",
        birth_year=year - age - 1,
        **extra,
    )


class TestAgeRules:
    def test_a_child_under_thirteen_cannot_register(self, accounts, this_year):
        with pytest.raises(ValidationFailed) as caught:
            enrol(accounts, this_year, age=11)
        assert caught.value.code == "too_young"

    def test_the_refusal_says_the_app_still_works(self, accounts, this_year):
        with pytest.raises(ValidationFailed, match="without an account"):
            enrol(accounts, this_year, age=11)

    def test_a_fourteen_year_old_must_name_a_guardian(self, accounts, this_year):
        with pytest.raises(ValidationFailed) as caught:
            enrol(accounts, this_year, age=14)
        assert caught.value.code == "guardian_email_required"

    def test_the_guardian_cannot_be_the_student(self, accounts, this_year):
        with pytest.raises(ValidationFailed, match="different from your own"):
            enrol(accounts, this_year, age=14, guardian_email="sam@school.test")

    def test_a_fourteen_year_old_registers_with_a_guardian(self, accounts, this_year):
        result = enrol(accounts, this_year, age=14, guardian_email="mum@home.test")
        assert result.consent is not None
        assert result.consent.address == "mum@home.test"

    def test_a_seventeen_year_old_needs_no_guardian(self, accounts, this_year):
        assert enrol(accounts, this_year).consent is None

    def test_age_errs_young_because_only_the_year_is_known(self, accounts, this_year):
        # Somebody born in this year minus 16 might still be 15 today.
        assert accounts.age_from_year(this_year - 16) == 15
        assert accounts.needs_guardian(this_year - 16) is True


class TestRegistration:
    def test_the_email_is_stored_folded(self, accounts, this_year):
        result = enrol(accounts, this_year, email="  Sam@School.TEST ")
        assert result.account.email == "sam@school.test"

    def test_a_second_account_on_the_same_address_is_refused(self, accounts, this_year):
        enrol(accounts, this_year)
        with pytest.raises(ValidationFailed) as caught:
            enrol(accounts, this_year, email="SAM@SCHOOL.TEST")
        assert caught.value.code == "email_taken"

    def test_the_display_name_is_tidied(self, accounts, this_year):
        result = accounts.register(
            email="a@b.test", password=STRONG_PASSWORD,
            display_name="  Sam   Lee  ", birth_year=this_year - 18,
        )
        assert result.account.display_name == "Sam Lee"

    def test_a_blank_name_is_refused(self, accounts, this_year):
        with pytest.raises(ValidationFailed) as caught:
            accounts.register(email="a@b.test", password=STRONG_PASSWORD,
                              display_name="   ", birth_year=this_year - 18)
        assert caught.value.code == "bad_name"

    def test_a_weak_password_is_refused(self, accounts, this_year):
        with pytest.raises(ValidationFailed) as caught:
            accounts.register(email="a@b.test", password="password123",
                              display_name="Sam", birth_year=this_year - 18)
        assert caught.value.code == "weak_password"

    def test_a_refused_registration_stores_nothing(self, accounts, store, this_year):
        with pytest.raises(ValidationFailed):
            accounts.register(email="a@b.test", password="password123",
                              display_name="Sam", birth_year=this_year - 18)
        assert store.scalar("SELECT COUNT(*) FROM accounts") == 0

    def test_registration_can_be_closed(self, store, settings, this_year):
        from dataclasses import replace

        accounts = Accounts(store, replace(settings, registration_open=False))
        with pytest.raises(Forbidden) as caught:
            enrol(accounts, this_year)
        assert caught.value.code == "registration_closed"


class TestGates:
    def test_an_unverified_account_cannot_sync(self, accounts, this_year):
        result = enrol(accounts, this_year)
        with pytest.raises(Forbidden) as caught:
            accounts.require_ready(result.account)
        assert caught.value.code == "email_not_verified"

    def test_confirming_the_address_opens_the_gate(self, accounts, this_year):
        result = enrol(accounts, this_year)
        confirmed = accounts.confirm_email(result.verification.token)
        accounts.require_ready(confirmed)

    def test_a_verified_child_still_waits_for_a_guardian(self, accounts, this_year):
        result = enrol(accounts, this_year, age=14, guardian_email="mum@home.test")
        confirmed = accounts.confirm_email(result.verification.token)
        with pytest.raises(ConsentRequired):
            accounts.require_ready(confirmed)

    def test_consent_opens_the_gate(self, accounts, this_year):
        result = enrol(accounts, this_year, age=14, guardian_email="mum@home.test")
        accounts.confirm_email(result.verification.token)
        approved = accounts.grant_consent(result.consent.token)
        accounts.require_ready(approved)

    def test_withdrawing_consent_closes_it_again(self, accounts, this_year):
        result = enrol(accounts, this_year, age=14, guardian_email="mum@home.test")
        accounts.confirm_email(result.verification.token)
        approved = accounts.grant_consent(result.consent.token)
        accounts.withdraw_consent(approved)
        with pytest.raises(ConsentRequired):
            accounts.require_ready(accounts.by_id(approved.id))


class TestLinks:
    def test_a_link_works_once(self, accounts, this_year):
        result = enrol(accounts, this_year)
        accounts.confirm_email(result.verification.token)
        with pytest.raises(ValidationFailed) as caught:
            accounts.confirm_email(result.verification.token)
        assert caught.value.code == "link_invalid"

    def test_asking_again_retires_the_old_link(self, accounts, this_year):
        result = enrol(accounts, this_year)
        accounts.resend_verification(result.account)
        with pytest.raises(ValidationFailed):
            accounts.confirm_email(result.verification.token)

    def test_an_unknown_token_is_refused(self, accounts, this_year):
        enrol(accounts, this_year)
        with pytest.raises(ValidationFailed):
            accounts.confirm_email("a token nobody issued")

    def test_a_verified_address_is_not_sent_another_link(self, accounts, this_year):
        result = enrol(accounts, this_year)
        confirmed = accounts.confirm_email(result.verification.token)
        assert accounts.resend_verification(confirmed) is None


class TestSigningIn:
    def test_the_right_password_works(self, accounts, this_year):
        enrol(accounts, this_year)
        assert accounts.authenticate(
            email="sam@school.test", password=STRONG_PASSWORD
        ).email == "sam@school.test"

    def test_a_different_capitalisation_still_signs_in(self, accounts, this_year):
        enrol(accounts, this_year)
        assert accounts.authenticate(email="SAM@School.test", password=STRONG_PASSWORD)

    def test_the_wrong_password_is_refused(self, accounts, this_year):
        enrol(accounts, this_year)
        with pytest.raises(SignInFailed):
            accounts.authenticate(email="sam@school.test", password="not the one")

    def test_an_unknown_address_gives_the_same_answer(self, accounts, this_year):
        enrol(accounts, this_year)
        with pytest.raises(SignInFailed) as unknown:
            accounts.authenticate(email="ghost@school.test", password=STRONG_PASSWORD)
        with pytest.raises(SignInFailed) as wrong:
            accounts.authenticate(email="sam@school.test", password="not the one")
        assert unknown.value.message == wrong.value.message

    def test_repeated_failures_lock_sign_in(self, accounts, this_year):
        enrol(accounts, this_year)
        for _ in range(MAX_FAILURES):
            with pytest.raises(SignInFailed):
                accounts.authenticate(email="sam@school.test", password="wrong one")
        with pytest.raises(TooManyAttempts):
            accounts.authenticate(email="sam@school.test", password=STRONG_PASSWORD)

    def test_the_lock_is_per_address(self, accounts, this_year):
        enrol(accounts, this_year)
        accounts.register(email="other@school.test", password=STRONG_PASSWORD,
                          display_name="Other", birth_year=this_year - 18)
        for _ in range(MAX_FAILURES):
            with pytest.raises(SignInFailed):
                accounts.authenticate(email="sam@school.test", password="wrong one")
        assert accounts.authenticate(email="other@school.test", password=STRONG_PASSWORD)


class TestSessions:
    def _signed_in(self, accounts, this_year):
        result = enrol(accounts, this_year)
        account = accounts.confirm_email(result.verification.token)
        return account, accounts.start_session(account, device_label="Laptop")

    def test_refreshing_rotates_the_token(self, accounts, this_year):
        account, pair = self._signed_in(accounts, this_year)
        _, rotated = accounts.refresh_session(pair.refresh_token)
        assert rotated.refresh_token != pair.refresh_token

    def test_replaying_a_spent_token_kills_the_family(self, accounts, this_year):
        account, pair = self._signed_in(accounts, this_year)
        _, rotated = accounts.refresh_session(pair.refresh_token)
        with pytest.raises(NotAuthenticated) as caught:
            accounts.refresh_session(pair.refresh_token)
        assert caught.value.code == "refresh_reused"
        with pytest.raises(NotAuthenticated):
            accounts.refresh_session(rotated.refresh_token)

    def test_signing_out_ends_the_session(self, accounts, this_year):
        account, pair = self._signed_in(accounts, this_year)
        assert accounts.end_session(pair.refresh_token)
        with pytest.raises(NotAuthenticated) as caught:
            accounts.refresh_session(pair.refresh_token)
        assert caught.value.code == "refresh_signed_out"

    def test_a_revoked_session_reports_why_rather_than_theft(self, accounts, this_year):
        """A password reset is not a stolen token, and must not say so."""
        account, pair = self._signed_in(accounts, this_year)
        link = accounts.begin_password_reset(account.email)
        accounts.complete_password_reset(link.token, "a different pass phrase")
        with pytest.raises(NotAuthenticated) as caught:
            accounts.refresh_session(pair.refresh_token)
        assert caught.value.code == "refresh_password_reset"
        assert "password" in caught.value.message.lower()

    def test_sessions_are_capped(self, accounts, this_year):
        from pulse_server.accounts import MAX_SESSIONS_PER_ACCOUNT

        account, _ = self._signed_in(accounts, this_year)
        for _ in range(MAX_SESSIONS_PER_ACCOUNT + 3):
            accounts.start_session(account)
        live = accounts.store.scalar(
            "SELECT COUNT(*) FROM sessions WHERE account_id = ? AND revoked_at IS NULL",
            (account.id,),
        )
        assert live == MAX_SESSIONS_PER_ACCOUNT


class TestPasswords:
    def test_a_reset_for_an_unknown_address_does_nothing(self, accounts):
        assert accounts.begin_password_reset("ghost@school.test") is None

    def test_a_reset_changes_the_password(self, accounts, this_year):
        enrol(accounts, this_year)
        link = accounts.begin_password_reset("sam@school.test")
        accounts.complete_password_reset(link.token, "a different pass phrase")
        with pytest.raises(SignInFailed):
            accounts.authenticate(email="sam@school.test", password=STRONG_PASSWORD)
        assert accounts.authenticate(
            email="sam@school.test", password="a different pass phrase"
        )

    def test_a_weak_new_password_keeps_the_link_usable(self, accounts, this_year):
        """Getting the password wrong should not cost them the email."""
        enrol(accounts, this_year)
        link = accounts.begin_password_reset("sam@school.test")
        with pytest.raises(ValidationFailed):
            accounts.complete_password_reset(link.token, "password")
        accounts.complete_password_reset(link.token, "a different pass phrase")

    def test_changing_a_password_needs_the_current_one(self, accounts, this_year):
        result = enrol(accounts, this_year)
        with pytest.raises(SignInFailed) as caught:
            accounts.change_password(result.account, "not it", "a different pass phrase")
        assert caught.value.code == "wrong_password"


class TestClosing:
    def test_a_closed_account_cannot_sign_in(self, accounts, this_year):
        result = enrol(accounts, this_year)
        accounts.close_account(result.account)
        with pytest.raises(SignInFailed):
            accounts.authenticate(email="sam@school.test", password=STRONG_PASSWORD)

    def test_closing_erases_the_server_copy(self, accounts, store, this_year):
        result = enrol(accounts, this_year)
        store.execute(
            """
            INSERT INTO sync_records
                (account_id, kind, uuid, payload, client_updated_at, revision)
            VALUES (?, 'activity', 'u1', '{}', '2026-01-01', 1)
            """,
            (result.account.id,),
        )
        accounts.close_account(result.account, erase=True)
        assert store.scalar("SELECT COUNT(*) FROM sync_records") == 0

    def test_closing_unlinks_rather_than_deletes_reports(self, accounts, store, this_year):
        result = enrol(accounts, this_year)
        store.execute(
            """
            INSERT INTO telemetry_events (account_id, install_id, kind, app_version, platform)
            VALUES (?, 'install-abcdef12', 'app_started', '1.0.0', 'win32')
            """,
            (result.account.id,),
        )
        accounts.close_account(result.account)
        row = store.one("SELECT account_id FROM telemetry_events")
        assert row is not None and row["account_id"] is None
