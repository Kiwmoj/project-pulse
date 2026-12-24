"""Signing in, and what signing in actually does.

The wording matters as much as the buttons. A student who sees "Sign in" at
the top of a settings page reasonably assumes the application needs it, and
PULSE does not: an account copies records to a server so a second computer
can find them, and nothing else.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton, QWidget

from pulse.core.logging_setup import get_logger
from pulse.services.account_service import AccountService, SyncReport
from pulse.ui.dialogs.account_dialog import CREATE, SIGN_IN, AccountDialog
from pulse.ui.dialogs.close_account_dialog import CloseAccountDialog
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.replaced_values import ReplacedValuesDialog
from pulse.ui.pages.settings.shared import say, status_label
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import secondary
from pulse.ui.work import Worker

logger = get_logger(__name__)


class AccountCard(Card):
    """The optional account: signing in, syncing, and closing it."""

    #: Signed in or out. The shell's footer says where the records are, and
    #: has to stop saying "all data stored on this device" once that is false.
    account_changed = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        accounts: AccountService,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Your account",
            "Optional - for using PULSE on more than one computer",
            theme=theme,
            icon_name="users",
            parent=parent,
        )
        self.theme = theme
        self._accounts = accounts
        self._worker = Worker(self)

        self.add_widget(
            secondary(
                "PULSE works with no account at all, and everything you record "
                "is kept in the database on this computer either way. An "
                "account keeps a copy on a PULSE server as well, so you can "
                "sign in somewhere else and find your work there. Signing out "
                "never removes anything from this computer.",
                parent=self,
                wrap=True,
            )
        )

        self._status = status_label(self, wrap=True)
        self.add_widget(self._status)

        self._actions = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        self._sign_in_button = self._action(
            "Sign in", lambda: self._open_account(SIGN_IN)
        )
        self._create_button = self._action(
            "Create an account", lambda: self._open_account(CREATE)
        )
        self._sync_button = self._action("Sync now", self.sync_now)
        self._sign_out_button = self._action("Sign out", self._sign_out)

        # Shown only while the address is unconfirmed. Without it a student
        # whose email never arrived is stuck with an account that can never
        # sync and no way to ask again.
        self._resend_button = self._action(
            "Send the confirmation email again", self._resend_verification
        )

        # Only meaningful once something has actually been replaced, but the
        # count lives on the server, so the button is offered whenever the
        # student is signed in and says plainly when there is nothing to show.
        self._replaced_button = self._action(
            "Earlier versions kept on the server",
            self.show_replaced_values,
            tooltip=(
                "When two computers change the same record, PULSE keeps the "
                "later change and the server keeps the earlier one. This "
                "shows them."
            ),
        )

        self._close_button = self._action(
            "Close my account",
            self._close_account,
            tooltip=(
                "Closes the account on the server and erases its copy of your "
                "records. Everything on this computer stays."
            ),
        )

        self._actions.add_widgets(
            [
                self._sign_in_button,
                self._create_button,
                self._sync_button,
                self._replaced_button,
                self._resend_button,
                self._sign_out_button,
                self._close_button,
            ]
        )
        self.add_widget(self._actions)

        self._sync_status = status_label(self, wrap=True)
        self.add_widget(self._sync_status)
        self.refresh()

    def _action(self, text: str, slot, *, tooltip: str = "") -> QPushButton:
        """One of this card's row of ghost buttons."""
        button = QPushButton(text, self)
        button.setObjectName("GhostButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    # ---------------------------------------------------------------- state

    def refresh(self) -> None:
        summary = self._accounts.summary()
        signed_in = bool(summary.get("signed_in"))
        self.account_changed.emit()
        self._sign_in_button.setVisible(not signed_in)
        self._create_button.setVisible(not signed_in)
        self._sync_button.setVisible(signed_in)
        self._replaced_button.setVisible(signed_in)
        self._sign_out_button.setVisible(signed_in)
        self._close_button.setVisible(signed_in)
        self._resend_button.setVisible(
            signed_in and bool(summary.get("needs_verifying"))
        )

        if not signed_in:
            say(
                self._status,
                "Not signed in. Everything you record stays on this computer.",
            )
        else:
            waiting = int(summary.get("waiting_to_send") or 0)
            bits = [f"Signed in as {summary.get('email')} on {summary.get('server')}."]
            blocked = str(summary.get("waiting_for") or "")
            if blocked:
                # Say what is being waited for rather than only that nothing
                # is happening. A student whose email never arrived otherwise
                # has no idea anything is wrong, let alone what.
                bits.append(f"Not syncing yet: waiting for {blocked}.")
                if waiting:
                    bits.append(
                        f"{waiting} record is ready to send and is safe on this "
                        "computer meanwhile."
                        if waiting == 1
                        else f"{waiting} records are ready to send and are safe "
                        "on this computer meanwhile."
                    )
            else:
                bits.append(f"Last synced: {summary.get('last_sync_at') or 'never'}.")
                bits.append(
                    f"{waiting} record{'s' if waiting != 1 else ''} waiting to be sent."
                    if waiting
                    else "Nothing is waiting to be sent."
                )
            say(self._status, " ".join(bits))
        if summary.get("last_error"):
            say(self._sync_status, str(summary["last_error"]))

    # ------------------------------------------------------- signing in

    def _open_account(self, mode: str) -> None:
        dialog = AccountDialog(self.theme, self._accounts, mode=mode, parent=self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            next_step = dialog.outcome.get("next_step")
            if next_step == "guardian_consent":
                say(
                    self._sync_status,
                    "Account created. We have emailed a parent or guardian a "
                    "link to approve it, and emailed you a link to confirm "
                    "your address. Nothing syncs until both are done - your "
                    "records are on this computer meanwhile.",
                )
            elif next_step == "verify_email":
                say(
                    self._sync_status,
                    "Account created. Check your email for a link to confirm "
                    "the address, then press Sync now.",
                )
            else:
                say(self._sync_status, "Signed in.")
                self.sync_now()
        self.refresh()

    def _sign_out(self) -> None:
        waiting = int(self._accounts.summary().get("waiting_to_send") or 0)
        warning = (
            f"\n\n{waiting} record{'s' if waiting != 1 else ''} have not been "
            "sent to the server yet. They stay on this computer and will be "
            "sent when you sign in again."
            if waiting
            else ""
        )
        if not confirm(
            self.theme,
            title="Sign out of PULSE?",
            question=(
                "Your records stay on this computer and nothing is deleted "
                "anywhere." + warning
            ),
            confirm_text="Sign out",
            parent=self,
        ):
            return
        self._worker.run(
            self._accounts.sign_out,
            on_done=lambda _: (say(self._sync_status, "Signed out."), self.refresh()),
            on_failed=lambda e: (say(self._sync_status, str(e)), self.refresh()),
        )

    # ---------------------------------------------------------- syncing

    def sync_now(self) -> None:
        if self._worker.busy:
            return
        self._sync_button.setEnabled(False)
        say(self._sync_status, "Syncing…")
        self._worker.run(
            self._accounts.sync_now,
            on_done=self._synced,
            on_failed=self._sync_failed,
        )

    def _synced(self, report: SyncReport) -> None:
        self._sync_button.setEnabled(True)
        say(self._sync_status, report.describe())
        for kind, record_uuid, why in report.skipped:
            logger.info("Sync skipped %s %s: %s", kind, record_uuid, why)
        self.refresh()

    def _sync_failed(self, error: Exception) -> None:
        self._sync_button.setEnabled(True)
        say(
            self._sync_status,
            f"{getattr(error, 'message', str(error))} Nothing on this computer "
            "has changed.",
        )
        self.refresh()

    # ------------------------------------------------- replaced values

    def show_replaced_values(self) -> None:
        """Fetch the values syncing replaced, then show them.

        Public because the header's notice area leads here: a notice saying a
        value was replaced that then only scrolled the student to a button
        would be asking them to find it twice.
        """
        if self._worker.busy or not self._accounts.signed_in():
            # Reading them needs the account's token. Signed out there is
            # nothing to ask with, and the button is not on screen either.
            return
        self._replaced_button.setEnabled(False)
        say(self._sync_status, "Asking the server what it kept…")
        self._worker.run(
            self._accounts.replaced_values,
            on_done=self._replaced_values_ready,
            on_failed=self._replaced_values_failed,
        )

    def _replaced_values_ready(self, values: list) -> None:
        self._replaced_button.setEnabled(True)
        say(self._sync_status, "")
        ReplacedValuesDialog(self.theme, values, parent=self).exec()

    def _replaced_values_failed(self, error: Exception) -> None:
        self._replaced_button.setEnabled(True)
        say(
            self._sync_status,
            f"{getattr(error, 'message', str(error))} Nothing on this computer "
            "has changed.",
        )

    # ----------------------------------------------------- confirmation

    def _resend_verification(self) -> None:
        if self._worker.busy:
            return
        self._resend_button.setEnabled(False)
        say(self._sync_status, "Asking the server to send it again…")
        self._worker.run(
            self._accounts.resend_verification,
            on_done=self._resent,
            on_failed=self._resend_failed,
        )

    def _resent(self, answer: dict) -> None:
        self._resend_button.setEnabled(True)
        say(
            self._sync_status,
            "Sent. Check your inbox, and the spam folder."
            if answer.get("sent")
            else str(answer.get("detail") or "That address is already confirmed."),
        )
        self.refresh()

    def _resend_failed(self, error: Exception) -> None:
        self._resend_button.setEnabled(True)
        say(self._sync_status, getattr(error, "message", str(error)))

    # --------------------------------------------------------- closing

    def _close_account(self) -> None:
        if self._worker.busy:
            return
        account = self._accounts.account()
        if account is None:
            return
        dialog = CloseAccountDialog(
            self.theme, email=account.email or "this account", parent=self
        )
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        password, erase = dialog.password, dialog.erase
        say(self._sync_status, "Closing the account…")
        self._worker.run(
            lambda: self._accounts.close_account(password=password, erase=erase),
            on_done=self._closed,
            on_failed=lambda error: (
                say(self._sync_status, getattr(error, "message", str(error))),
                self.refresh(),
            ),
        )

    def _closed(self, answer: dict) -> None:
        say(
            self._sync_status,
            str(answer.get("detail"))
            or "The account is closed. Your records on this computer are untouched.",
        )
        self.refresh()
