"""Signing in to a PULSE server, or creating an account on one.

Two things this form is careful about.

The first is that an account is optional and the student should be able to
tell. PULSE works with no account at all; what an account buys is finding your
records on a second computer. The form says that rather than implying a
sign-in is the way in.

The second is age. Most people using PULSE are at school, so the form asks the
year they were born, and if that puts them under the server's consent age it
asks for a parent or guardian's address and says plainly what happens next: the
account is made, and it does nothing until the guardian follows a link. The
server enforces all of this; the form's job is to stop somebody filling in a
page and only then being told.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPushButton, QSpinBox, QWidget

from pulse.core.datetime_utils import today
from pulse.services.account_service import DEFAULT_SERVER, AccountService
from pulse.services.remote import RemoteError
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.segmented import SegmentedControl
from pulse.ui.work import Worker

SIGN_IN = "sign_in"
CREATE = "create"


class AccountDialog(PulseDialog):
    """Sign in, or create an account, on a PULSE server."""

    def __init__(
        self,
        theme: ThemeManager,
        accounts: AccountService,
        *,
        mode: str = SIGN_IN,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme,
            title="Your PULSE account",
            subtitle=(
                "PULSE keeps your records on this computer whether or not you "
                "have an account. An account keeps a copy on a server as well, "
                "so you can sign in on another computer and find your work."
            ),
            submit_text="Sign in",
            width=460,
            parent=parent,
        )
        self._accounts = accounts
        self._worker = Worker(self)
        self._mode = mode
        self._server_facts: dict[str, Any] = {}
        self.outcome: dict[str, Any] = {}

        # ------------------------------------------------------------ mode
        self._modes = SegmentedControl(
            [("Sign in", SIGN_IN), ("Create an account", CREATE)],
            current=mode,
            parent=self,
        )
        self._modes.changed.connect(self._mode_changed)
        self.body.addWidget(self._modes)

        # ---------------------------------------------------------- server
        self._server = QLineEdit(accounts.server_url() or DEFAULT_SERVER, self)
        self._server.setPlaceholderText("https://pulse.example.com")
        self._server_field = FormField(
            "Server address",
            self._server,
            hint=(
                "Whoever runs your PULSE server gives you this. It is not a "
                "website you can browse to."
            ),
            parent=self,
        )
        self.body.addWidget(self._server_field)

        self._server_note = styled_label("", "FieldHint", parent=self, wrap=True)
        self._server_note.setVisible(False)
        self.body.addWidget(self._server_note)

        # ------------------------------------------------------------- who
        self._email = QLineEdit(self)
        self._email.setPlaceholderText("you@school.example")
        self.body.addWidget(FormField("Email address", self._email, parent=self))

        self._password = QLineEdit(self)
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self._password_field = FormField(
            "Password",
            self._password,
            hint="At least 10 characters. A short phrase beats a short word.",
            parent=self,
        )
        self.body.addWidget(self._password_field)

        # -------------------------------------------------- creating only
        self._name = QLineEdit(self)
        self._name.setPlaceholderText("The name you want to be called")
        self._name_field = FormField("Your name", self._name, parent=self)
        self.body.addWidget(self._name_field)

        self._birth_year = QSpinBox(self)
        self._birth_year.setRange(today().year - 100, today().year)
        self._birth_year.setValue(today().year - 16)
        self._birth_year.setGroupSeparatorShown(False)
        self._birth_year.valueChanged.connect(lambda _: self._sync_guardian())
        self._birth_year_field = FormField(
            "The year you were born",
            self._birth_year,
            hint=(
                "The year only, never the full date. It is asked so the server "
                "knows whether a parent or guardian has to approve the account."
            ),
            parent=self,
        )
        self.body.addWidget(self._birth_year_field)

        self._guardian = QLineEdit(self)
        self._guardian.setPlaceholderText("a.parent@example.com")
        self._guardian_field = FormField(
            "A parent or guardian's email",
            self._guardian,
            hint="",
            parent=self,
        )
        self.body.addWidget(self._guardian_field)

        self._forgot = QPushButton("I have forgotten my password", self)
        self._forgot.setObjectName("GhostButton")
        self._forgot.setCursor(Qt.CursorShape.PointingHandCursor)
        self._forgot.clicked.connect(self._send_reset)
        self.body.addWidget(self._forgot)

        self._reset_note = styled_label("", "FieldHint", parent=self, wrap=True)
        self._reset_note.setVisible(False)
        self.body.addWidget(self._reset_note)

        self._mode_changed(mode)
        self._check_server()

    # ------------------------------------------------------------ switching

    def _mode_changed(self, mode: str) -> None:
        self._mode = mode
        creating = mode == CREATE
        for field in (self._name_field, self._birth_year_field):
            field.setVisible(creating)
        self._password_field.set_hint(
            "At least 10 characters. A short phrase beats a short word."
            if creating
            else ""
        )
        self._forgot.setVisible(not creating)
        self._submit.setText("Create account" if creating else "Sign in")
        self._sync_guardian()
        self.clear_message()
        self.adjustSize()

    def _consent_age(self) -> int:
        return int(self._server_facts.get("consent_age") or 16)

    def _minimum_age(self) -> int:
        return int(self._server_facts.get("min_age") or 13)

    def _age(self) -> int:
        """Age in whole years, erring young: only the year is known."""
        return today().year - self._birth_year.value() - 1

    def _sync_guardian(self) -> None:
        needed = self._mode == CREATE and self._age() < self._consent_age()
        self._guardian_field.setVisible(needed)
        if needed:
            self._guardian_field.set_hint(
                f"Because you are under {self._consent_age()}, the account is "
                "created but does nothing until a parent or guardian follows a "
                "link we email them. Your records stay on this computer either "
                "way."
            )
        self.adjustSize()

    # -------------------------------------------------------------- server

    def _check_server(self) -> None:
        address = self._server.text().strip()
        if not address:
            return
        self._server_note.setText("Checking that address…")
        self._server_note.setVisible(True)
        self._worker.run(
            lambda: self._accounts.check_server(address),
            on_done=self._server_answered,
            on_failed=self._server_unreachable,
        )

    def _server_answered(self, facts: dict[str, Any]) -> None:
        self._server_facts = facts
        bits = [
            f"Accounts for ages {facts.get('min_age')} and over.",
            f"Under {facts.get('consent_age')} needs a guardian's approval.",
        ]
        if not facts.get("registration_open", True):
            bits.append("This server is not taking new accounts.")
        if not facts.get("can_send_email", True):
            bits.append(
                "It cannot send email yet, so confirmation links will not arrive."
            )
        self._server_note.setText(" ".join(bits))
        self._server_note.setVisible(True)
        self._sync_guardian()

    def _server_unreachable(self, error: Exception) -> None:
        message = getattr(error, "message", str(error))
        self._server_note.setText(message)
        self._server_note.setVisible(True)

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self._server.text().strip():
            problems.append("Enter the address of your PULSE server.")
        if "@" not in self._email.text():
            problems.append("Enter your email address.")
        if not self._password.text():
            problems.append("Enter your password.")
        if self._mode == CREATE:
            if not self._name.text().strip():
                problems.append("Enter the name you want to be called.")
            if len(self._password.text()) < 10:
                problems.append("Use a password of at least 10 characters.")
            if self._age() < self._minimum_age():
                problems.append(
                    f"Accounts on this server are for ages {self._minimum_age()} "
                    "and over. PULSE still works on this computer without one: "
                    "everything is there, it just stays on this machine."
                )
            elif self._age() < self._consent_age() and "@" not in self._guardian.text():
                problems.append("Enter a parent or guardian's email address.")
        return problems

    # ------------------------------------------------------ password reset

    def _send_reset(self) -> None:
        """Ask the server to email a reset link.

        The answer is the same whether or not the address has an account -
        the server will not say which addresses are registered, and neither
        will this.
        """
        address = self._email.text().strip()
        server = self._server.text().strip()
        if "@" not in address:
            self.show_message("Enter your email address first.")
            return
        if not server:
            self.show_message("Enter the address of your PULSE server first.")
            return
        self._forgot.setEnabled(False)
        self._reset_note.setText("Asking the server…")
        self._reset_note.setVisible(True)
        self._worker.run(
            lambda: self._accounts.begin_password_reset(address, server_url=server),
            on_done=self._reset_asked,
            on_failed=self._reset_failed,
        )

    def _reset_asked(self, answer: dict[str, Any]) -> None:
        self._forgot.setEnabled(True)
        self._reset_note.setText(
            str(answer.get("detail"))
            or "If there is an account with that address, a reset link is on "
            "its way. Check the inbox, and the spam folder."
        )

    def _reset_failed(self, error: Exception) -> None:
        self._forgot.setEnabled(True)
        self._reset_note.setText(getattr(error, "message", str(error)))

    # -------------------------------------------------------------- submit

    def _try_accept(self) -> None:
        problems = self.validate()
        if problems:
            self.show_message(problems[0])
            return
        if self._worker.busy:
            return

        self._set_working(True)
        address = self._server.text().strip()
        email = self._email.text().strip()
        password = self._password.text()

        if self._mode == CREATE:
            name = self._name.text().strip()
            year = self._birth_year.value()
            guardian = self._guardian.text().strip() or None
            work: Callable[[], dict[str, Any]] = lambda: self._accounts.register(
                server_url=address,
                email=email,
                password=password,
                display_name=name,
                birth_year=year,
                guardian_email=guardian,
            )
        else:
            work = lambda: self._accounts.sign_in(  # noqa: E731
                server_url=address, email=email, password=password
            )

        self._worker.run(work, on_done=self._succeeded, on_failed=self._refused)

    def _set_working(self, working: bool) -> None:
        self._submit.setEnabled(not working)
        self._submit.setText(
            "Working…"
            if working
            else ("Create account" if self._mode == CREATE else "Sign in")
        )
        if working:
            self.clear_message()

    def _succeeded(self, answer: dict[str, Any]) -> None:
        self.outcome = answer
        self._set_working(False)
        self.accept()

    def _refused(self, error: Exception) -> None:
        self._set_working(False)
        message = getattr(error, "message", str(error))
        code = getattr(error, "code", "")
        if code == "email_taken":
            self._modes.set_current(SIGN_IN)
            self._mode_changed(SIGN_IN)
        self.show_message(message)
