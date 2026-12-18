"""Accounts: registering, signing in, and the email flows around both.

The age rules are the part worth reading. PULSE is for high school students,
so most people registering are minors, and that changes what the server is
allowed to keep:

* Under :attr:`Settings.min_age` (13 by default) registration is refused
  outright. Collecting a child's personal information below that age needs
  verifiable parental consent, which is a process, not a checkbox, and this
  server does not implement one.
* Between that and :attr:`Settings.consent_age` the account is created but
  can do nothing until a guardian follows an emailed link. Signing in works;
  syncing and usage reporting do not.
* Only the birth *year* is asked for, never a full date of birth. It answers
  the only question the server needs to ask and is a far smaller thing to
  lose in a breach.

Sign-in failures answer identically whether or not the address is registered,
and spend the same time doing it, because a faster "no" for an unknown address
is a way of listing which students have accounts.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pulse_server import security
from pulse_server.config import Settings
from pulse_server.errors import (
    ConsentRequired,
    Forbidden,
    NotAuthenticated,
    SignInFailed,
    TooManyAttempts,
    ValidationFailed,
)
from pulse_server.storage import Account, Store, row_to_account

# A wrong password this many times inside the window locks sign-in for that
# address. The window is short because the point is to stop a script, not to
# punish somebody who mistyped.
MAX_FAILURES = 8
FAILURE_WINDOW = timedelta(minutes=15)
LOCKOUT = timedelta(minutes=15)

# How long an emailed link stays usable.
VERIFY_TTL = timedelta(days=7)
RESET_TTL = timedelta(hours=2)
CONSENT_TTL = timedelta(days=30)

MAX_SESSIONS_PER_ACCOUNT = 20

# Why a session stopped working, in words the student can act on. A refresh
# that fails for one of these is not suspicious, so it must not be reported as
# though somebody stole the token.
_REVOCATION_REASONS = {
    "signed_out": "You signed out on this computer. Sign in again.",
    "signed_out_everywhere": (
        "This account was signed out on every computer. Sign in again."
    ),
    "password_reset": (
        "The password for this account was changed, so every computer was "
        "signed out. Sign in with the new password."
    ),
    "consent_withdrawn": (
        "A parent or guardian withdrew approval for this account, so syncing "
        "has stopped. Your records on this computer are untouched."
    ),
    "account_closed": (
        "This account has been closed. Your records on this computer are "
        "untouched."
    ),
    "pruned": (
        "This account is signed in on too many computers, so the oldest was "
        "signed out. Sign in again."
    ),
}


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@dataclass(frozen=True, slots=True)
class LinkRequest:
    """A link that needs to reach somebody by email."""

    purpose: str
    token: str
    address: str
    account: Account

    @property
    def path(self) -> str:
        return {
            "verify_email": "verify-email",
            "reset_password": "reset-password",
            "guardian_consent": "guardian-consent",
        }[self.purpose]


@dataclass(frozen=True, slots=True)
class Registration:
    account: Account
    #: None when the address needed no confirming - a Google sign-in, where
    #: Google has already checked it.
    verification: LinkRequest | None
    consent: LinkRequest | None


class Accounts:
    """Everything that reads or writes the ``accounts`` table."""

    def __init__(self, store: Store, settings: Settings) -> None:
        self.store = store
        self.settings = settings

    # ------------------------------------------------------------- reading

    def by_email(self, email: str) -> Account | None:
        return row_to_account(
            self.store.one("SELECT * FROM accounts WHERE email = ?", (email,))
        )

    def by_id(self, account_id: int) -> Account | None:
        return row_to_account(
            self.store.one("SELECT * FROM accounts WHERE id = ?", (account_id,))
        )

    # ----------------------------------------------------------------- age

    def age_from_year(self, birth_year: int) -> int:
        """Age in whole years, erring young.

        Only the year is known, so somebody born this year's month later is
        still counted as the younger age. Erring that way keeps a fifteen
        year old from being treated as sixteen.
        """
        return security.now().year - birth_year - 1

    def needs_guardian(self, birth_year: int) -> bool:
        return self.age_from_year(birth_year) < self.settings.consent_age

    # ------------------------------------------------------------ registering

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        birth_year: int,
        guardian_email: str | None = None,
    ) -> Registration:
        if not self.settings.registration_open:
            raise Forbidden(
                "This server is not accepting new accounts at the moment.",
                code="registration_closed",
            )

        try:
            address = security.normalise_email(email)
        except ValueError as exc:
            raise ValidationFailed(str(exc), code="bad_email") from exc

        name = " ".join(display_name.split())
        if not name:
            raise ValidationFailed("Enter the name you want to be called.", code="bad_name")
        if len(name) > 80:
            raise ValidationFailed("That name is longer than 80 characters.", code="bad_name")

        this_year = security.now().year
        if birth_year < this_year - 120 or birth_year > this_year:
            raise ValidationFailed(
                "Enter the year you were born.", code="bad_birth_year"
            )

        age = self.age_from_year(birth_year)
        if age < self.settings.min_age:
            raise ValidationFailed(
                f"PULSE accounts are for students aged {self.settings.min_age} "
                "and over. You can still use PULSE on this computer without an "
                "account: everything works, it just stays on this machine.",
                code="too_young",
                status=403,
            )

        guardian = None
        if self.needs_guardian(birth_year):
            if not guardian_email:
                raise ValidationFailed(
                    "Because you are under "
                    f"{self.settings.consent_age}, a parent or guardian has to "
                    "approve the account. Enter an email address for them.",
                    code="guardian_email_required",
                )
            try:
                guardian = security.normalise_email(guardian_email)
            except ValueError as exc:
                raise ValidationFailed(
                    "That guardian email address does not look right.",
                    code="bad_guardian_email",
                ) from exc
            if guardian == address:
                raise ValidationFailed(
                    "The guardian's email has to be different from your own.",
                    code="bad_guardian_email",
                )

        try:
            security.check_password_quality(password, email=address)
        except security.PasswordRejected as exc:
            raise ValidationFailed(str(exc), code="weak_password") from exc

        password_hash = security.hash_password(password)

        with self.store.transaction() as connection:
            existing = self.by_email(address)
            if existing is not None:
                # Say the address is taken rather than inventing a success:
                # the person is standing at the screen and needs to know to
                # sign in instead. Enumeration is a real cost here, and the
                # alternative is an account they cannot reach and cannot fix.
                raise ValidationFailed(
                    "There is already an account with that email address. "
                    "Try signing in, or reset the password.",
                    code="email_taken",
                    status=409,
                )
            cursor = connection.execute(
                """
                INSERT INTO accounts
                    (email, password_hash, display_name, birth_year, guardian_email)
                VALUES (?, ?, ?, ?, ?)
                """,
                (address, password_hash, name, birth_year, guardian),
            )
            account_id = int(cursor.lastrowid)
            connection.execute(
                "INSERT INTO sync_state (account_id, revision) VALUES (?, 0)",
                (account_id,),
            )

        account = self.by_id(account_id)
        assert account is not None  # just inserted
        verification = self._issue_link(account, "verify_email", VERIFY_TTL, address)
        consent = None
        if guardian:
            consent = self._issue_link(account, "guardian_consent", CONSENT_TTL, guardian)
        return Registration(account=account, verification=verification, consent=consent)

    # ------------------------------------------------------- google sign-in

    def account_for_google(self, email: str) -> Account | None:
        """An existing account for a Google address, if there is one."""
        return self.by_email(email)

    def adopt_google_account(self, account: Account) -> Account:
        """Sign an existing account in via Google.

        Google has confirmed the address, which is the same thing our own
        confirmation email checks, so an account that reached us this way is
        confirmed by that fact. It does not shortcut anything else: a guardian
        still has to approve an under-age account.
        """
        if not account.email_verified:
            self.store.execute(
                """
                UPDATE accounts SET email_verified_at = datetime('now'),
                                    updated_at = datetime('now')
                WHERE id = ? AND email_verified_at IS NULL
                """,
                (account.id,),
            )
        self.store.execute(
            "UPDATE accounts SET last_seen_at = datetime('now') WHERE id = ?",
            (account.id,),
        )
        refreshed = self.by_id(account.id)
        assert refreshed is not None
        return refreshed

    def create_from_google(
        self,
        *,
        email: str,
        display_name: str,
        birth_year: int,
        guardian_email: str | None = None,
    ) -> Registration:
        """Make an account from a Google identity and a birth year.

        The birth year is not Google's to give - it will not tell you, and
        nothing about having a Google account implies an age. So it is asked
        for here, and the same rules apply as to any other registration: too
        young is refused, under the consent age waits for a guardian.

        No verification email is sent. Google has already confirmed the
        address, and asking somebody to confirm an address they just proved
        they own is noise.
        """
        if not self.settings.registration_open:
            raise Forbidden(
                "This server is not accepting new accounts at the moment.",
                code="registration_closed",
            )

        address = security.normalise_email(email)
        name = " ".join((display_name or "").split()) or address.split("@")[0]
        this_year = security.now().year
        if birth_year < this_year - 120 or birth_year > this_year:
            raise ValidationFailed("Enter the year you were born.", code="bad_birth_year")

        age = self.age_from_year(birth_year)
        if age < self.settings.min_age:
            raise ValidationFailed(
                f"PULSE accounts are for students aged {self.settings.min_age} "
                "and over. You can still use PULSE on this computer without an "
                "account: everything works, it just stays on this machine.",
                code="too_young",
                status=403,
            )

        guardian = None
        if self.needs_guardian(birth_year):
            if not guardian_email:
                raise ValidationFailed(
                    "Because you are under "
                    f"{self.settings.consent_age}, a parent or guardian has to "
                    "approve the account. Enter an email address for them.",
                    code="guardian_email_required",
                )
            guardian = security.normalise_email(guardian_email)
            if guardian == address:
                raise ValidationFailed(
                    "The guardian's email has to be different from your own.",
                    code="bad_guardian_email",
                )

        # No password, and no way to guess one into existence: a random secret
        # nobody holds, hashed. Signing in happens through Google, or by using
        # the password-reset flow to set one.
        unusable = security.hash_password(secrets.token_urlsafe(48))

        with self.store.transaction() as connection:
            if self.by_email(address) is not None:
                raise ValidationFailed(
                    "There is already an account with that email address.",
                    code="email_taken",
                    status=409,
                )
            cursor = connection.execute(
                """
                INSERT INTO accounts
                    (email, password_hash, display_name, birth_year,
                     guardian_email, email_verified_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                """,
                (address, unusable, name, birth_year, guardian),
            )
            account_id = int(cursor.lastrowid)
            connection.execute(
                "INSERT INTO sync_state (account_id, revision) VALUES (?, 0)",
                (account_id,),
            )

        account = self.by_id(account_id)
        assert account is not None
        consent = None
        if guardian:
            consent = self._issue_link(account, "guardian_consent", CONSENT_TTL, guardian)
        # verification deliberately omitted: Google already did it.
        return Registration(account=account, verification=None, consent=consent)

    # --------------------------------------------------------------- signing in

    def _recent_failures(self, email: str) -> int:
        since = _stamp(security.now() - FAILURE_WINDOW)
        return int(
            self.store.scalar(
                """
                SELECT COUNT(*) FROM login_attempts
                WHERE email = ? AND succeeded = 0 AND attempted_at >= ?
                """,
                (email, since),
            )
            or 0
        )

    def _record_attempt(self, email: str, source: str, ok: bool) -> None:
        self.store.execute(
            "INSERT INTO login_attempts (email, source, succeeded) VALUES (?, ?, ?)",
            (email, source[:64], 1 if ok else 0),
        )

    def authenticate(self, *, email: str, password: str, source: str = "") -> Account:
        try:
            address = security.normalise_email(email)
        except ValueError:
            security.dummy_verify()
            raise SignInFailed("That email address or password is not right.") from None

        if self._recent_failures(address) >= MAX_FAILURES:
            raise TooManyAttempts(
                "Too many sign-in attempts. Wait "
                f"{int(LOCKOUT.total_seconds() // 60)} minutes and try again, "
                "or reset the password."
            )

        account = self.by_email(address)
        if account is None:
            security.dummy_verify()
            self._record_attempt(address, source, False)
            raise SignInFailed("That email address or password is not right.")

        ok, replacement = security.verify_password(account.password_hash, password)
        self._record_attempt(address, source, ok)
        if not ok:
            raise SignInFailed("That email address or password is not right.")

        if replacement:
            self.store.execute(
                "UPDATE accounts SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
                (replacement, account.id),
            )
        if account.status == "locked":
            raise Forbidden(
                "This account has been locked. Contact whoever runs this "
                "PULSE server.",
                code="account_locked",
            )
        if account.status == "closed":
            raise SignInFailed("That email address or password is not right.")

        self.store.execute(
            "UPDATE accounts SET last_seen_at = datetime('now') WHERE id = ?",
            (account.id,),
        )
        return account

    def require_ready(self, account: Account) -> None:
        """Raise unless the account may sync and report.

        Signing in is allowed before this passes, so the person can see why
        they are stuck and resend the email.
        """
        if not account.email_verified:
            raise Forbidden(
                "Confirm your email address first. Check your inbox for the "
                "link, or ask for a new one.",
                code="email_not_verified",
            )
        if account.guardian_email and account.guardian_consent_at is None:
            raise ConsentRequired(
                "A parent or guardian still has to approve this account. "
                f"We sent a link to {account.guardian_email}.",
            )

    # ----------------------------------------------------------------- sessions

    def start_session(self, account: Account, *, device_label: str = "") -> security.TokenPair:
        session_id = uuid.uuid4().hex
        family_id = uuid.uuid4().hex
        return self._write_session(
            account, session_id=session_id, family_id=family_id, device_label=device_label
        )

    def _write_session(
        self, account: Account, *, session_id: str, family_id: str, device_label: str
    ) -> security.TokenPair:
        refresh = security.new_refresh_token()
        expires = security.now() + timedelta(days=self.settings.refresh_token_days)
        with self.store.transaction() as connection:
            connection.execute(
                """
                INSERT INTO sessions
                    (id, account_id, family_id, fingerprint, device_label, expires_at, last_used_at)
                VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
                """,
                (
                    session_id,
                    account.id,
                    family_id,
                    security.fingerprint(refresh),
                    (device_label or "")[:120],
                    _stamp(expires),
                ),
            )
            # Keep the newest sessions and drop the oldest beyond the cap, so
            # one account cannot grow an unbounded session table.
            connection.execute(
                """
                UPDATE sessions SET revoked_at = datetime('now'), revoked_cause = 'pruned'
                WHERE account_id = ? AND revoked_at IS NULL AND id NOT IN (
                    SELECT id FROM sessions
                    WHERE account_id = ? AND revoked_at IS NULL
                    ORDER BY created_at DESC LIMIT ?
                )
                """,
                (account.id, account.id, MAX_SESSIONS_PER_ACCOUNT),
            )
        access, ttl = security.mint_access_token(
            secret=self.settings.secret_key,
            subject=account.id,
            email=account.email,
            minutes=self.settings.access_token_minutes,
            session_id=session_id,
        )
        return security.TokenPair(access_token=access, refresh_token=refresh, expires_in=ttl)

    def refresh_session(self, refresh_token: str) -> tuple[Account, security.TokenPair]:
        marker = security.fingerprint(refresh_token)
        row = self.store.one("SELECT * FROM sessions WHERE fingerprint = ?", (marker,))
        if row is None:
            raise NotAuthenticated("Sign in again.", code="refresh_unknown")

        account = self.by_id(row["account_id"])
        if account is None or not account.is_active:
            raise NotAuthenticated("Sign in again.", code="refresh_unknown")

        if row["revoked_at"] is not None:
            cause = row["revoked_cause"] or "signed_out"
            if cause in {"rotated", "reuse"}:
                # This token was already exchanged for a newer one. Either the
                # client is retrying with a stale copy or somebody stole it;
                # the server cannot tell, so it assumes the worse case and
                # ends every session in the family. Signing in again is a
                # small cost next to leaving a stolen token working.
                self.store.execute(
                    """
                    UPDATE sessions SET revoked_at = datetime('now'), revoked_cause = 'reuse'
                    WHERE family_id = ? AND revoked_at IS NULL
                    """,
                    (row["family_id"],),
                )
                raise NotAuthenticated(
                    "That sign-in was already refreshed, so every session on "
                    "this account has been signed out as a precaution. Sign "
                    "in again.",
                    code="refresh_reused",
                )
            # Any other cause is something the account itself did, and the
            # person is owed the real reason rather than a theft warning.
            raise NotAuthenticated(
                _REVOCATION_REASONS.get(cause, "Sign in again."),
                code=f"refresh_{cause}",
            )

        if row["expires_at"] <= _stamp(security.now()):
            raise NotAuthenticated("That sign-in has expired. Sign in again.", code="refresh_expired")

        with self.store.transaction() as connection:
            connection.execute(
                """
                UPDATE sessions SET revoked_at = datetime('now'), revoked_cause = 'rotated'
                WHERE id = ?
                """,
                (row["id"],),
            )
        pair = self._write_session(
            account,
            session_id=uuid.uuid4().hex,
            family_id=row["family_id"],
            device_label=row["device_label"] or "",
        )
        return account, pair

    def end_session(self, refresh_token: str) -> bool:
        marker = security.fingerprint(refresh_token)
        cursor = self.store.execute(
            """
            UPDATE sessions SET revoked_at = datetime('now'), revoked_cause = 'signed_out'
            WHERE fingerprint = ? AND revoked_at IS NULL
            """,
            (marker,),
        )
        return cursor.rowcount > 0

    def end_all_sessions(self, account: Account, *, cause: str = "signed_out_everywhere") -> int:
        cursor = self.store.execute(
            """
            UPDATE sessions SET revoked_at = datetime('now'), revoked_cause = ?
            WHERE account_id = ? AND revoked_at IS NULL
            """,
            (cause, account.id),
        )
        return cursor.rowcount

    def session_live(self, session_id: str) -> bool:
        row = self.store.one(
            "SELECT revoked_at FROM sessions WHERE id = ?", (session_id,)
        )
        return row is not None and row["revoked_at"] is None

    # -------------------------------------------------------------- email links

    def _issue_link(
        self, account: Account, purpose: str, ttl: timedelta, address: str
    ) -> LinkRequest:
        token = security.new_link_token()
        with self.store.transaction() as connection:
            # One live link per purpose: a new request should make the old
            # email useless, or a forwarded old message still works.
            connection.execute(
                """
                UPDATE link_tokens SET used_at = datetime('now')
                WHERE account_id = ? AND purpose = ? AND used_at IS NULL
                """,
                (account.id, purpose),
            )
            connection.execute(
                """
                INSERT INTO link_tokens (account_id, purpose, fingerprint, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    account.id,
                    purpose,
                    security.fingerprint(token),
                    _stamp(security.now() + ttl),
                ),
            )
        return LinkRequest(purpose=purpose, token=token, address=address, account=account)

    def _spend_link(self, token: str, purpose: str) -> Account:
        row = self.store.one(
            "SELECT * FROM link_tokens WHERE fingerprint = ? AND purpose = ?",
            (security.fingerprint(token), purpose),
        )
        if row is None or row["used_at"] is not None:
            raise ValidationFailed(
                "That link has already been used or is not valid. Ask for a new one.",
                code="link_invalid",
            )
        if row["expires_at"] <= _stamp(security.now()):
            raise ValidationFailed(
                "That link has expired. Ask for a new one.", code="link_expired"
            )
        account = self.by_id(row["account_id"])
        if account is None:
            raise ValidationFailed("That link is not valid.", code="link_invalid")
        self.store.execute(
            "UPDATE link_tokens SET used_at = datetime('now') WHERE id = ?", (row["id"],)
        )
        return account

    def confirm_email(self, token: str) -> Account:
        account = self._spend_link(token, "verify_email")
        self.store.execute(
            """
            UPDATE accounts SET email_verified_at = datetime('now'),
                                updated_at = datetime('now')
            WHERE id = ? AND email_verified_at IS NULL
            """,
            (account.id,),
        )
        refreshed = self.by_id(account.id)
        assert refreshed is not None
        return refreshed

    def resend_verification(self, account: Account) -> LinkRequest | None:
        if account.email_verified:
            return None
        return self._issue_link(account, "verify_email", VERIFY_TTL, account.email)

    def grant_consent(self, token: str) -> Account:
        account = self._spend_link(token, "guardian_consent")
        self.store.execute(
            """
            UPDATE accounts SET guardian_consent_at = datetime('now'),
                                updated_at = datetime('now')
            WHERE id = ? AND guardian_consent_at IS NULL
            """,
            (account.id,),
        )
        refreshed = self.by_id(account.id)
        assert refreshed is not None
        return refreshed

    def withdraw_consent(self, account: Account) -> None:
        """A guardian changed their mind. Stop the account and sign it out."""
        with self.store.transaction() as connection:
            connection.execute(
                """
                UPDATE accounts SET guardian_consent_at = NULL,
                                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (account.id,),
            )
        self.end_all_sessions(account, cause="consent_withdrawn")

    def begin_password_reset(self, email: str) -> LinkRequest | None:
        """Start a reset. Returns None when there is nothing to reset.

        The caller answers the same either way; this returning None is how the
        server avoids sending mail to an address that never registered.
        """
        try:
            address = security.normalise_email(email)
        except ValueError:
            return None
        account = self.by_email(address)
        if account is None or account.status == "closed":
            return None
        return self._issue_link(account, "reset_password", RESET_TTL, address)

    def complete_password_reset(self, token: str, new_password: str) -> Account:
        account = self._spend_link(token, "reset_password")
        try:
            security.check_password_quality(new_password, email=account.email)
        except security.PasswordRejected as exc:
            # Put the link back: the password was the problem, not the link,
            # and making them request a new email to try a better password is
            # a punishment for getting it nearly right.
            self.store.execute(
                "UPDATE link_tokens SET used_at = NULL WHERE fingerprint = ? AND purpose = ?",
                (security.fingerprint(token), "reset_password"),
            )
            raise ValidationFailed(str(exc), code="weak_password") from exc

        self.store.execute(
            """
            UPDATE accounts SET password_hash = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (security.hash_password(new_password), account.id),
        )
        # A reset is also the answer to "somebody else knows my password".
        self.end_all_sessions(account, cause="password_reset")
        refreshed = self.by_id(account.id)
        assert refreshed is not None
        return refreshed

    def change_password(self, account: Account, current: str, new_password: str) -> None:
        ok, _ = security.verify_password(account.password_hash, current)
        if not ok:
            raise SignInFailed("That is not your current password.", code="wrong_password")
        try:
            security.check_password_quality(new_password, email=account.email)
        except security.PasswordRejected as exc:
            raise ValidationFailed(str(exc), code="weak_password") from exc
        self.store.execute(
            "UPDATE accounts SET password_hash = ?, updated_at = datetime('now') WHERE id = ?",
            (security.hash_password(new_password), account.id),
        )

    # ----------------------------------------------------------------- closing

    def close_account(self, account: Account, *, erase: bool = True) -> None:
        """Close an account and, by default, erase what it synced.

        The desktop copy is untouched: closing an account here is withdrawing
        from the server, not deleting the student's training history.
        """
        with self.store.transaction() as connection:
            if erase:
                connection.execute("DELETE FROM sync_records WHERE account_id = ?", (account.id,))
                connection.execute("DELETE FROM sync_conflicts WHERE account_id = ?", (account.id,))
                connection.execute(
                    "UPDATE sync_state SET revision = 0 WHERE account_id = ?", (account.id,)
                )
                connection.execute(
                    "UPDATE telemetry_events SET account_id = NULL WHERE account_id = ?",
                    (account.id,),
                )
            connection.execute(
                """
                UPDATE accounts
                SET status = 'closed', updated_at = datetime('now'),
                    guardian_email = NULL
                WHERE id = ?
                """,
                (account.id,),
            )
        self.end_all_sessions(account, cause="account_closed")
