"""Password rules, hashing and tokens."""

from __future__ import annotations

import pytest

from pulse_server import security


class TestPasswordQuality:
    def test_accepts_a_passphrase(self):
        security.check_password_quality("a long enough pass phrase")

    @pytest.mark.parametrize(
        "password",
        ["short", "123456789", "password123", "qwerty123", "pulse123"],
    )
    def test_refuses_weak_choices(self, password):
        with pytest.raises(security.PasswordRejected):
            security.check_password_quality(password)

    def test_refuses_the_email_address(self):
        with pytest.raises(security.PasswordRejected, match="email address"):
            security.check_password_quality(
                "sam.lee-extra-text", email="sam.lee@school.test"
            )

    def test_refuses_surrounding_space(self):
        with pytest.raises(security.PasswordRejected, match="space"):
            security.check_password_quality("  a long pass phrase  ")

    def test_refuses_too_few_distinct_characters(self):
        with pytest.raises(security.PasswordRejected, match="repeats"):
            security.check_password_quality("ababababababab")


class TestHashing:
    def test_round_trip(self):
        stored = security.hash_password("a long enough pass phrase")
        assert stored.startswith("$argon2id$")
        ok, replacement = security.verify_password(stored, "a long enough pass phrase")
        assert ok and replacement is None

    def test_wrong_password_fails(self):
        stored = security.hash_password("a long enough pass phrase")
        assert security.verify_password(stored, "not it at all")[0] is False

    def test_a_damaged_hash_does_not_raise(self):
        assert security.verify_password("not-a-hash", "anything")[0] is False

    def test_the_same_password_hashes_differently(self):
        a = security.hash_password("a long enough pass phrase")
        b = security.hash_password("a long enough pass phrase")
        assert a != b, "a per-password salt should make these differ"


class TestAccessTokens:
    SECRET = "k" * 40

    def _token(self, **overrides):
        kwargs = dict(
            secret=self.SECRET, subject=7, email="sam@school.test",
            minutes=15, session_id="session-1",
        )
        kwargs.update(overrides)
        return security.mint_access_token(**kwargs)

    def test_claims_survive_the_round_trip(self):
        token, ttl = self._token()
        claims = security.read_access_token(token, secret=self.SECRET)
        assert ttl == 900
        assert claims["sub"] == "7"
        assert claims["sid"] == "session-1"

    def test_another_key_cannot_read_it(self):
        token, _ = self._token()
        with pytest.raises(security.TokenInvalid):
            security.read_access_token(token, secret="a completely different signing key, long enough")

    def test_an_expired_token_is_refused(self):
        token, _ = self._token(minutes=-1)
        with pytest.raises(security.TokenInvalid, match="expired"):
            security.read_access_token(token, secret=self.SECRET)

    def test_rubbish_is_refused(self):
        with pytest.raises(security.TokenInvalid):
            security.read_access_token("not.a.token", secret=self.SECRET)


class TestRefreshTokens:
    def test_fingerprint_matches_only_its_own_token(self):
        token = security.new_refresh_token()
        marker = security.fingerprint(token)
        assert security.tokens_match(marker, token)
        assert not security.tokens_match(marker, security.new_refresh_token())

    def test_tokens_are_not_stored_in_the_clear(self):
        token = security.new_refresh_token()
        assert token not in security.fingerprint(token)


class TestEmail:
    def test_folds_the_whole_address(self):
        assert security.normalise_email("  Sam@School.TEST ") == "sam@school.test"

    def test_one_person_gets_one_account(self):
        assert security.normalise_email("Sam@school.test") == security.normalise_email(
            "sam@SCHOOL.test"
        )

    @pytest.mark.parametrize("bad", ["", "no-at-sign", "two@@at.test", "a@b", "a b@c.test"])
    def test_refuses_what_is_not_an_address(self, bad):
        with pytest.raises(ValueError):
            security.normalise_email(bad)


class TestShortEmailLocalParts:
    """A short local part must not make every password unchoosable."""

    def test_a_one_letter_address_does_not_block_a_good_phrase(self):
        security.check_password_quality("a long enough pass phrase", email="a@b.test")

    def test_a_short_address_does_not_block_a_good_phrase(self):
        security.check_password_quality("a long enough pass phrase", email="jo@school.test")

    def test_a_real_name_in_the_password_is_still_refused(self):
        with pytest.raises(security.PasswordRejected, match="email address"):
            security.check_password_quality(
                "samlee plus some more", email="samlee@school.test"
            )
