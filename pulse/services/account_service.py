"""Signing in, staying signed in, and running a sync.

This sits between the interface and two things that can both fail: a network
and a database. Its job is to make sure a failure in either leaves the
student's records untouched and leaves them with a sentence they can act on.

Access tokens last about a quarter of an hour, so almost every call begins by
noticing the token has expired and exchanging the refresh token for a new pair.
That happens here rather than in the interface, which should not have to know
what a token is.

Everything blocks. The interface runs it on a worker thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from pulse.core.logging_setup import get_logger
from pulse.services.remote import NotSignedIn, RemoteClient, RemoteError
from pulse.services.sync_service import ApplyResult, SyncAccount, SyncService

logger = get_logger(__name__)

DEFAULT_SERVER = "http://127.0.0.1:8000"

#: Refresh this long before the access token actually expires, so a slow
#: request cannot finish after its own token has died.
EXPIRY_MARGIN = timedelta(seconds=60)

#: Most records to move in one sync, so a first sync of a long history makes
#: visible progress instead of one request that might time out.
ROUNDS = 20


@dataclass(frozen=True, slots=True)
class SyncReport:
    """What one sync did, in terms the interface can show."""

    sent: int = 0
    received: int = 0
    removed: int = 0
    rejected: int = 0
    still_waiting: int = 0
    skipped: list[tuple[str, str, str]] = None  # type: ignore[assignment]
    unreadable: int = 0
    """Records left on the server because this version cannot read them.

    Counted separately from the rest of :attr:`skipped`, which will arrive by
    themselves once the records they point at do. These will not, so they are
    said out loud instead of being left to a log file.
    """

    revision: int = 0
    message: str = ""

    def __post_init__(self) -> None:
        if self.skipped is None:
            object.__setattr__(self, "skipped", [])

    @property
    def total(self) -> int:
        """How many records actually moved, in either direction.

        Zero means a sync happened and changed nothing, which is the normal
        case and the one the interface should stay quiet about.
        """
        return self.sent + self.received + self.removed

    def describe(self) -> str:
        if self.message:
            return self.message
        parts = []
        if self.sent:
            parts.append(f"sent {self.sent}")
        if self.received:
            parts.append(f"received {self.received}")
        if self.removed:
            parts.append(f"removed {self.removed}")
        if self.rejected:
            parts.append(f"{self.rejected} kept on the server's copy")
        if self.still_waiting:
            parts.append(f"{self.still_waiting} still to send")
        if not parts and not self.unreadable:
            return "Already up to date."
        if self.unreadable:
            # Never silent. A record that stayed on the server is a record the
            # student cannot see here, and they are owed the reason.
            many = self.unreadable != 1
            left = (
                f"{self.unreadable} record{'s' if many else ''} "
                f"{'were' if many else 'was'} left on the server because this "
                f"version of PULSE cannot read {'them' if many else 'it'} yet. "
                f"Updating PULSE will bring {'them' if many else 'it'} in."
            )
            if not parts:
                return left
            return "Synced: " + ", ".join(parts) + ". " + left
        return "Synced: " + ", ".join(parts) + "."


class AccountService:
    """Account state on this computer, and the calls that change it."""

    def __init__(
        self,
        sync: SyncService,
        *,
        client_factory: Callable[[str], RemoteClient] = RemoteClient,
        device_label: str = "",
        settings: Any = None,
    ) -> None:
        self._sync = sync
        self._client_factory = client_factory
        self._device_label = device_label
        #: Optional. Used only to remember where to start pulling again when a
        #: record could not be read; without it the sync still works, it just
        #: cannot offer those records a second chance after an update.
        self._settings = settings

    # ------------------------------------- records a later version can read

    def _unreadable_from(self) -> int:
        if self._settings is None:
            return 0
        try:
            return int(self._settings.unreadable_from())
        except (AttributeError, TypeError, ValueError):
            return 0

    def _remember_unreadable_from(self, revision: int) -> None:
        if self._settings is None:
            return
        try:
            self._settings.set_unreadable_from(max(0, int(revision)))
        except (AttributeError, TypeError, ValueError):  # pragma: no cover
            logger.debug("Could not remember where to resume pulling from")

    # ------------------------------------------------------------- state

    def account(self) -> SyncAccount | None:
        return self._sync.account()

    def server_url(self) -> str:
        account = self._sync.account()
        return account.server_url if account else DEFAULT_SERVER

    def signed_in(self) -> bool:
        account = self._sync.account()
        return bool(account and account.signed_in)

    def summary(self) -> dict[str, Any]:
        return self._sync.summary()

    def _client(self, server_url: str | None = None) -> RemoteClient:
        return self._client_factory(server_url or self.server_url())

    # ------------------------------------------------------------- tokens

    @staticmethod
    def _expiry(expires_in: Any) -> str | None:
        try:
            seconds = int(expires_in)
        except (TypeError, ValueError):
            return None
        moment = datetime.now(timezone.utc) + timedelta(seconds=seconds)
        return moment.strftime("%Y-%m-%d %H:%M:%S")

    def _token_expired(self, account: SyncAccount) -> bool:
        if not account.access_token:
            return True
        if not account.access_expires_at:
            return True
        try:
            expires = datetime.strptime(
                account.access_expires_at, "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            return True
        return datetime.now(timezone.utc) + EXPIRY_MARGIN >= expires

    def access_token(self) -> str:
        """A token good for the next call, refreshing it if necessary."""
        account = self._sync.account()
        if account is None or not account.signed_in:
            raise NotSignedIn("Sign in to sync your records.", code="not_signed_in")
        if not self._token_expired(account):
            return account.access_token or ""

        logger.debug("Access token expired; exchanging the refresh token")
        answer = self._client(account.server_url).refresh(account.refresh_token or "")
        tokens = answer.get("tokens") or {}
        self._sync.update_tokens(tokens, self._expiry(tokens.get("expires_in")))
        return str(tokens.get("access_token") or "")

    # --------------------------------------------------------- signing in

    def check_server(self, server_url: str) -> dict[str, Any]:
        """Ask a server what it is, before trusting it with a password."""
        answer = self._client(server_url).health()
        if "min_age" not in answer or answer.get("status") != "ok":
            raise RemoteError(
                "That address answered, but it does not look like a PULSE "
                "server. Check it and try again.",
                code="not_a_pulse_server",
            )
        return answer

    def register(
        self,
        *,
        server_url: str,
        email: str,
        password: str,
        display_name: str,
        birth_year: int,
        guardian_email: str | None = None,
    ) -> dict[str, Any]:
        client = self._client(server_url)
        answer = client.register(
            email=email,
            password=password,
            display_name=display_name,
            birth_year=birth_year,
            guardian_email=guardian_email,
            device_label=self._device_label,
        )
        self._adopt(server_url, answer, fresh_account=True)
        return answer

    def sign_in(self, *, server_url: str, email: str, password: str) -> dict[str, Any]:
        client = self._client(server_url)
        answer = client.login(
            email=email, password=password, device_label=self._device_label
        )
        previous = self._sync.account()
        changed_account = bool(
            previous
            and previous.email
            and previous.email != (answer.get("account") or {}).get("email")
        )
        self._adopt(server_url, answer, fresh_account=changed_account)
        return answer

    def _adopt(self, server_url: str, answer: dict[str, Any], *, fresh_account: bool) -> None:
        account = answer.get("account") or {}
        tokens = answer.get("tokens") or {}
        if fresh_account:
            # A different account's copy has nothing to do with these records,
            # so every one of them is news to it.
            self._sync.forget_everything_synced()
        self._sync.remember_sign_in(
            server_url=server_url,
            account=account,
            tokens=tokens,
            expires_at=self._expiry(tokens.get("expires_in")),
        )

    def google_sign_in_available(self, server_url: str) -> bool:
        """Whether this server has been set up for Google sign-in."""
        try:
            return bool(self.check_server(server_url).get("google_sign_in"))
        except RemoteError:
            return False

    def begin_google(self, server_url: str):
        """Open the browser and wait for the one-time code. Blocking."""
        from pulse.services.google_sign_in import sign_in_with_google

        return sign_in_with_google(server_url)

    def finish_google(
        self,
        *,
        server_url: str,
        code: str,
        birth_year: int | None = None,
        guardian_email: str | None = None,
    ) -> dict[str, Any]:
        """Swap the one-time code for PULSE tokens and remember the account."""
        answer = self._client(server_url).exchange_google(
            code=code,
            birth_year=birth_year,
            guardian_email=guardian_email,
            device_label=self._device_label,
        )
        previous = self._sync.account()
        changed_account = bool(
            previous
            and previous.email
            and previous.email != (answer.get("account") or {}).get("email")
        )
        self._adopt(server_url, answer, fresh_account=changed_account)
        return answer

    def sign_out(self) -> None:
        """Tell the server, then forget the tokens here either way.

        If the server cannot be reached the local tokens are still cleared: a
        student asking to sign out on a shared computer has to end up signed
        out, and the session expires on its own.
        """
        account = self._sync.account()
        if account and account.refresh_token:
            try:
                self._client(account.server_url).logout(account.refresh_token)
            except RemoteError as error:
                logger.info("Sign-out could not reach the server: %s", error.message)
        self._sync.sign_out()

    def refresh_account(self) -> dict[str, Any]:
        """Re-read the account, to notice a confirmation or a consent."""
        answer = self._client().me(self.access_token())
        account = self._sync.account()
        if account:
            self._sync.remember_sign_in(
                server_url=account.server_url,
                account=answer,
                tokens={
                    "access_token": account.access_token,
                    "refresh_token": account.refresh_token,
                },
                expires_at=account.access_expires_at,
            )
        return answer

    def resend_verification(self) -> dict[str, Any]:
        return self._client().resend_verification(self.access_token())

    def begin_password_reset(self, email: str, *, server_url: str | None = None) -> dict[str, Any]:
        return self._client(server_url).begin_password_reset(email)

    def close_account(self, *, password: str, erase: bool = True) -> dict[str, Any]:
        answer = self._client().close_account(
            self.access_token(), password=password, erase=erase
        )
        self._sync.sign_out()
        return answer

    # --------------------------------------------------------------- sync

    def sync_now(self) -> SyncReport:
        """Send what is waiting, then take what has arrived."""
        account = self._sync.account()
        if account is None or not account.signed_in:
            return SyncReport(message="Not signed in, so nothing was synced.")

        client = self._client(account.server_url)
        sent = received = removed = rejected = unreadable = 0
        skipped: list[tuple[str, str, str]] = []
        deferred: list[dict] = []

        # How far this computer has *pulled*. Deliberately separate from
        # anything a push returns. A push answers with the account's revision
        # after it, which counts this computer's own writes too - using it as
        # the pull cursor skips straight past everything the other computer
        # sent earlier, and the second computer stays empty while reporting a
        # successful sync. The cursor only ever moves over records that have
        # actually been applied here.
        cursor = account.revision

        # Where to *ask* from, which is not always the cursor. If an earlier
        # sync met a record this version could not read, the cursor moved past
        # it - it had to, or the pull would ask for the same page forever - so
        # asking from the cursor would never mention it again, not even after
        # PULSE is updated and could read it perfectly well. While that marker
        # is set, every sync starts from just before it. The records in
        # between arrive again and write nothing: _write recognises a row that
        # already says exactly this, so they cost a comparison each and are not
        # counted as received.
        resume_from = self._unreadable_from()
        at = cursor if resume_from <= 0 else min(cursor, resume_from - 1)
        lowest_unreadable = 0

        try:
            token = self.access_token()

            # --- send ---------------------------------------------------
            for _ in range(ROUNDS):
                waiting = self._sync.pending()
                if not waiting:
                    break
                answer = client.push(
                    token, [r.as_json() for r in waiting], self._device_label
                )
                outcomes = {
                    o.get("uuid"): o.get("status") for o in answer.get("outcomes") or []
                }
                accepted = [
                    r
                    for r in waiting
                    if outcomes.get(r.uuid) in {"stored", "unchanged"}
                ]
                self._sync.mark_pushed(accepted)
                sent += sum(1 for r in accepted if not r.deleted)
                removed += sum(1 for r in accepted if r.deleted)
                rejected += int(answer.get("rejected_older") or 0)
                if len(accepted) < len(waiting):
                    # Something was refused and will be refused again; stop
                    # rather than spinning on the same batch.
                    break

            # --- receive ------------------------------------------------
            for _ in range(ROUNDS):
                answer = client.pull(token, since=at)
                records = answer.get("records") or []
                if not records:
                    break
                result: ApplyResult = self._sync.apply(records)
                received += result.applied
                removed += result.deleted
                unreadable += result.unreadable
                deferred.extend(result.deferred)
                # A record waiting on a reference has not finished yet: its
                # fate is settled by the retry below, so it is not reported
                # from here.
                waiting_now = {
                    (r.get("kind"), r.get("uuid") or "") for r in result.deferred
                }
                skipped.extend(
                    entry for entry in result.skipped
                    if (entry[0], entry[1]) not in waiting_now
                )

                if result.lowest_unreadable and (
                    lowest_unreadable == 0
                    or result.lowest_unreadable < lowest_unreadable
                ):
                    lowest_unreadable = result.lowest_unreadable

                highest = max(
                    (int(r.get("revision") or 0) for r in records), default=at
                )
                if highest <= at:
                    # Nothing moved forward; another round would ask for the
                    # same page again.
                    break
                at = highest
                cursor = max(cursor, highest)
                if not answer.get("more"):
                    break

            # Records that were only waiting on a reference get one more go,
            # now that every page has been pulled and the reference they were
            # waiting for has had its chance to arrive. Without this they
            # would sit behind the cursor, which has moved on, and never be
            # sent again - a record lost without anyone being told.
            if deferred:
                again = self._sync.apply(deferred)
                received += again.applied
                removed += again.deleted
                unreadable += again.unreadable
                # Whatever is still skipped after the second pass genuinely is
                # waiting - its reference is not on the server either - and
                # that is what the student is told.
                skipped.extend(again.skipped)
                if again.lowest_unreadable and (
                    lowest_unreadable == 0
                    or again.lowest_unreadable < lowest_unreadable
                ):
                    lowest_unreadable = again.lowest_unreadable

            # Either there is still something back there to come back for, or
            # this version has caught up and the marker is cleared.
            self._remember_unreadable_from(lowest_unreadable)

            self._sync.note_sync(cursor)

        except NotSignedIn as error:
            self._sync.note_error(error.message)
            self._sync.sign_out()
            return SyncReport(message=error.message)
        except RemoteError as error:
            self._sync.note_error(error.message)
            return SyncReport(message=error.message, still_waiting=self._sync.pending_count())

        return SyncReport(
            sent=sent,
            received=received,
            removed=removed,
            rejected=rejected,
            still_waiting=self._sync.pending_count(),
            skipped=skipped,
            unreadable=unreadable,
            revision=cursor,
        )
