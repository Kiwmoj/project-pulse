"""Signing in to a PULSE server, or creating an account on one.

Laid out the way sign-in screens have settled: one centred card, the mark at
the top, a large plain heading, the fields under it, and the quiet actions as
text beside the one button that submits. It is a familiar shape because the
shape is good - there is exactly one thing to do and it is obvious which.

Familiar, but **not** anybody else's. The mark is PULSE's and so are the
colours. A sign-in screen dressed as Google's, asking for a password, is the
precise shape of a phishing page, and the people most likely to be caught by
one are the people this application is for.

Three things it is careful about beyond looks.

An account is optional, and the screen says so. "Continue without an account"
is on it, under a rule, with a line explaining that nothing is lost by taking
it - because nothing is.

Age. Most people using PULSE are at school, so creating an account asks the
year they were born, and if that puts them under the server's consent age it
asks for a guardian's address and says plainly what happens next. The server
enforces this; the form's job is to stop somebody filling in a page and only
then being told.

And it admits PULSE provides no server. Somebody runs one. A student who fills
this in and then discovers there is nowhere to send it has been misled.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from pulse.core.datetime_utils import today
from pulse.services.account_service import AccountService
from pulse.ui.dialogs.base import PulseDialog
from pulse.ui.dialogs.fields import FormField
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.labels import styled_label
from pulse.ui.widgets.layout_helpers import hbox, vbox
from pulse.ui.work import Worker

SIGN_IN = "sign_in"
CREATE = "create"
#: Google has said who they are; PULSE still needs the one thing Google will
#: never tell it.
GOOGLE_PROFILE = "google_profile"
#: Chosen to carry on with no account at all. Only offered at start-up.
WITHOUT = "without"

#: Taller than the usual control. These three fields are the whole screen.
FIELD_HEIGHT = 38


class AccountDialog(PulseDialog):
    """Sign in, create an account, or carry on without one."""

    def __init__(
        self,
        theme: ThemeManager,
        accounts: AccountService,
        *,
        mode: str = SIGN_IN,
        offer_without_account: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            theme,
            title="Your PULSE account",
            submit_text="Sign in",
            width=470,
            show_header=False,
            parent=parent,
        )
        self._accounts = accounts
        self._worker = Worker(self)
        self._mode = mode
        self._server_facts: dict[str, Any] = {}
        self.outcome: dict[str, Any] = {}
        #: What the student did. WITHOUT when they declined or closed it.
        self.choice = WITHOUT

        self._frame.setObjectName("SignInFrame")
        self._footer.setObjectName("SignInFooter")
        # Tighter than a form dialog. There are only ever three or six fields
        # here, and the whole screen fitting without a scrollbar matters more
        # than the breathing room - a sign-in page you have to scroll is one
        # where the button you need is the thing hidden.
        self.body.setSpacing(8)

        # ------------------------------------------------------------ mark
        mark = QLabel(self)
        mark.setFixedSize(40, 40)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setPixmap(theme.brand_pixmap(36))
        crest = hbox(spacing=0)
        crest.addStretch(1)
        crest.addWidget(mark)
        crest.addStretch(1)
        self.body.addLayout(crest)
        self.body.addSpacing(4)

        self._heading = styled_label(
            "Sign in", "SignInHeading", parent=self,
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        self.body.addWidget(self._heading)
        self._subheading = styled_label(
            "", "SignInSubheading", parent=self, wrap=True,
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        self.body.addWidget(self._subheading)
        self.body.addSpacing(10)

        # ---------------------------------------------------------- fields
        # Empty when this computer has no account, so the placeholder shows
        # and the hint below is the whole truth. Pre-filling an address PULSE
        # does not serve - loopback above all - puts a value in the box that
        # the student did not choose and that answers nothing when they press
        # the button.
        self._server = QLineEdit(accounts.server_url(), self)
        self._server.setPlaceholderText("https://pulse.example.com")
        self._server.setMinimumHeight(FIELD_HEIGHT)
        self._server_field = FormField(
            "PULSE server",
            self._server,
            hint="PULSE does not run one of these; whoever set yours up does.",
            parent=self,
        )
        self.body.addWidget(self._server_field)

        # Shown only when there is something to say. The server's age rules
        # are not news - they are enforced at the birth-year field, with an
        # explanation - so in the ordinary case this stays out of the way and
        # the hint above keeps saying the thing a student actually needs to
        # know: that PULSE does not provide a server.
        self._server_note = styled_label("", "SignInAside", parent=self, wrap=True)
        self._server_note.setVisible(False)
        self.body.addWidget(self._server_note)

        # Once this computer knows which server it talks to, the address is
        # not a question any more - it is a setting, and a setting on a
        # sign-in screen is clutter in the one place clutter costs most. It
        # collapses to a line of text with a way back to it.
        self._server_line = QPushButton("", self)
        self._server_line.setObjectName("SignInLink")
        self._server_line.setCursor(Qt.CursorShape.PointingHandCursor)
        self._server_line.clicked.connect(self._show_server_field)
        self.body.addWidget(self._server_line, 0, Qt.AlignmentFlag.AlignLeft)

        self._email = QLineEdit(self)
        self._email.setPlaceholderText("you@school.example")
        self._email.setMinimumHeight(FIELD_HEIGHT)
        self._email_field = FormField("Email", self._email, parent=self)
        self.body.addWidget(self._email_field)

        self._password = QLineEdit(self)
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        self._password.setMinimumHeight(FIELD_HEIGHT)
        self._password_field = FormField("Password", self._password, parent=self)
        self.body.addWidget(self._password_field)

        # ------------------------------------------------- creating only
        self._name = QLineEdit(self)
        self._name.setPlaceholderText("What you want to be called")
        self._name.setMinimumHeight(FIELD_HEIGHT)
        self._name_field = FormField("Your name", self._name, parent=self)
        self.body.addWidget(self._name_field)

        self._birth_year = QSpinBox(self)
        self._birth_year.setRange(today().year - 100, today().year)
        self._birth_year.setValue(today().year - 16)
        self._birth_year.setGroupSeparatorShown(False)
        self._birth_year.setMinimumHeight(FIELD_HEIGHT)
        self._birth_year.valueChanged.connect(lambda _: self._sync_guardian())
        self._birth_year_field = FormField(
            "Year you were born",
            self._birth_year,
            hint="The year only, never the full date.",
            parent=self,
        )
        self.body.addWidget(self._birth_year_field)

        self._guardian = QLineEdit(self)
        self._guardian.setPlaceholderText("a.parent@example.com")
        self._guardian.setMinimumHeight(FIELD_HEIGHT)
        self._guardian_field = FormField(
            "A parent or guardian's email", self._guardian, parent=self
        )
        self.body.addWidget(self._guardian_field)

        # Text, not Google's "G" mark. The official button needs their brand
        # asset pack and has rules about how it may be drawn; a lookalike logo
        # drawn from memory is worse than no logo, especially on a screen
        # asking for a password.
        self._google = QPushButton("Continue with Google", self)
        self._google.setObjectName("GhostButton")
        self._google.setCursor(Qt.CursorShape.PointingHandCursor)
        self._google.setMinimumHeight(FIELD_HEIGHT)
        self._google.clicked.connect(self._start_google)
        self._google.setVisible(False)
        self.body.addWidget(self._google)

        self._google_note = styled_label("", "SignInAside", parent=self, wrap=True)
        self._google_note.setVisible(False)
        self.body.addWidget(self._google_note)

        self._forgot = QPushButton("Forgotten your password?", self)
        self._forgot.setObjectName("SignInLink")
        self._forgot.setCursor(Qt.CursorShape.PointingHandCursor)
        self._forgot.clicked.connect(self._send_reset)
        self.body.addWidget(self._forgot, 0, Qt.AlignmentFlag.AlignLeft)

        self._reset_note = styled_label("", "SignInAside", parent=self, wrap=True)
        self._reset_note.setVisible(False)
        self.body.addWidget(self._reset_note)

        # --------------------------------------------- without an account
        self._without_block = QFrame(self)
        without_layout = vbox(self._without_block, margins=0, spacing=4)
        rule = QFrame(self._without_block)
        rule.setObjectName("SignInRule")
        rule.setFixedHeight(1)
        without_layout.addSpacing(4)
        without_layout.addWidget(rule)
        without_layout.addSpacing(4)

        self._without = QPushButton(
            "Continue without an account", self._without_block
        )
        self._without.setObjectName("SignInLink")
        self._without.setCursor(Qt.CursorShape.PointingHandCursor)
        self._without.clicked.connect(self._chose_without)
        without_layout.addWidget(self._without, 0, Qt.AlignmentFlag.AlignLeft)
        without_layout.addWidget(
            styled_label(
                "Everything works without one, and you can sign in later "
                "from Settings without losing anything.",
                "SignInAside",
                parent=self._without_block,
                wrap=True,
            )
        )
        self._offer_without = offer_without_account
        self._without_block.setVisible(offer_without_account)
        self.body.addWidget(self._without_block)

        # ------------------------------------------------- the other mode
        self._switch = QPushButton("", self._footer)
        self._switch.setObjectName("SignInLink")
        self._switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._switch.clicked.connect(self._flip)
        self._footer.layout().insertWidget(1, self._switch)
        self._cancel.setVisible(False)
        self._submit.setCursor(Qt.CursorShape.PointingHandCursor)

        #: Set once Google has handed back a code and PULSE still needs an age.
        self._google_code: str | None = None

        # Remembered already? Then do not ask again on the way in.
        self._collapse_server(bool(accounts.account()))
        self._apply_mode(mode)
        self._check_server()

    # -------------------------------------------------------------- server

    def _collapse_server(self, collapse: bool) -> None:
        """Show the address as a line of text, or as a field to edit."""
        self._server_field.setVisible(not collapse)
        self._server_line.setVisible(collapse)
        if collapse:
            address = self._server.text().strip()
            self._server_line.setText(f"{address}  ·  Change")
        self.fit()

    def _show_server_field(self) -> None:
        self._collapse_server(False)
        self._server.setFocus()

    # --------------------------------------------------------------- modes

    def _flip(self) -> None:
        self._apply_mode(CREATE if self._mode == SIGN_IN else SIGN_IN)

    def _apply_mode(self, mode: str) -> None:
        self._mode = mode
        creating = mode == CREATE
        finishing = mode == GOOGLE_PROFILE

        if finishing:
            self._heading.setText("Almost there")
            self._subheading.setText(
                "Google does not tell anybody your age, so PULSE has to ask"
            )
        else:
            self._heading.setText("Create your account" if creating else "Sign in")
            self._subheading.setText(
                "to keep your work on more than one computer"
                if creating
                else "to find your work on this computer too"
            )

        # Finishing a Google sign-in needs none of these: Google has said who
        # they are and there is no PULSE password to set.
        for field in (self._email_field, self._password_field):
            field.setVisible(not finishing)
        self._name_field.setVisible(creating)
        self._birth_year_field.setVisible(creating or finishing)
        self._google.setVisible(
            not finishing and bool(self._server_facts.get("google_sign_in"))
        )
        self._google_note.setVisible(False)
        self._password_field.set_hint(
            "At least 10 characters. A short phrase beats a short word."
            if creating
            else ""
        )
        self._forgot.setVisible(not creating and not finishing)
        self._reset_note.setVisible(False)
        self._without_block.setVisible(self._offer_without and not finishing)
        self._switch.setVisible(not finishing)
        self._submit.setText(
            "Finish" if finishing else ("Create account" if creating else "Sign in")
        )
        self._switch.setText(
            "I already have an account" if creating else "Create an account"
        )
        self._sync_guardian()
        self.clear_message()
        self.fit()

    def _consent_age(self) -> int:
        return int(self._server_facts.get("consent_age") or 16)

    def _minimum_age(self) -> int:
        return int(self._server_facts.get("min_age") or 13)

    def _age(self) -> int:
        """Age in whole years, erring young: only the year is known."""
        return today().year - self._birth_year.value() - 1

    def _sync_guardian(self) -> None:
        needed = self._mode in (CREATE, GOOGLE_PROFILE) and (
            self._age() < self._consent_age()
        )
        self._guardian_field.setVisible(needed)
        if needed:
            self._guardian_field.set_hint(
                f"Because you are under {self._consent_age()}, the account is "
                "made but does nothing until a parent or guardian follows a "
                "link we email them. Your records stay on this computer either "
                "way."
            )
        self.fit()

    # -------------------------------------------------------------- server

    def _check_server(self) -> None:
        address = self._server.text().strip()
        if not address:
            return
        self._server_note.setVisible(False)
        self._worker.run(
            lambda: self._accounts.check_server(address),
            on_done=self._server_answered,
            on_failed=self._server_unreachable,
        )

    def _server_answered(self, facts: dict[str, Any]) -> None:
        self._server_facts = facts
        trouble = []
        if not facts.get("registration_open", True):
            trouble.append("This server is not taking new accounts.")
        if not facts.get("can_send_email", True):
            trouble.append(
                "It cannot send email, so no confirmation link will arrive and "
                "the account will not be able to sync."
            )
        self._server_note.setText(" ".join(trouble))
        self._server_note.setVisible(bool(trouble))
        self._google.setVisible(
            self._mode != GOOGLE_PROFILE and bool(facts.get("google_sign_in"))
        )
        self._sync_guardian()
        self.fit()

    def _server_unreachable(self, error: Exception) -> None:
        self._server_note.setText(getattr(error, "message", str(error)))
        self._server_note.setVisible(True)
        self.fit()

    # ------------------------------------------------------ password reset

    def _send_reset(self) -> None:
        address = self._email.text().strip()
        server = self._server.text().strip()
        if "@" not in address:
            self.show_message("Enter your email address first.")
            return
        if not server:
            self.show_message("Enter your PULSE server's address first.")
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

    # ------------------------------------------------------ google sign-in

    def _start_google(self) -> None:
        """Open the browser, then wait for the server to hand a code back."""
        server = self._server.text().strip()
        if not server:
            self.show_message("Enter your PULSE server's address first.")
            return
        if self._worker.busy:
            return
        self._google.setEnabled(False)
        self._google.setText("Waiting for your browser…")
        self._google_note.setText(
            "A browser window has opened. Choose your Google account there, "
            "then come back."
        )
        self._google_note.setVisible(True)
        self.fit()
        self._worker.run(
            lambda: self._accounts.begin_google(server),
            on_done=self._google_came_back,
            on_failed=self._google_failed,
        )

    def _google_came_back(self, result: Any) -> None:
        self._google.setEnabled(True)
        self._google.setText("Continue with Google")
        self._google_code = result.code
        if result.needs_profile:
            # Google has confirmed who they are and will never say how old
            # they are. That question is PULSE's, and it is not optional.
            self._google_note.setVisible(False)
            self._apply_mode(GOOGLE_PROFILE)
            return
        self._finish_google()

    def _finish_google(self) -> None:
        server = self._server.text().strip()
        code = self._google_code or ""
        birth_year = (
            self._birth_year.value() if self._mode == GOOGLE_PROFILE else None
        )
        guardian = (
            self._guardian.text().strip() or None
            if self._mode == GOOGLE_PROFILE
            else None
        )
        self._set_working(True)
        self._worker.run(
            lambda: self._accounts.finish_google(
                server_url=server,
                code=code,
                birth_year=birth_year,
                guardian_email=guardian,
            ),
            on_done=self._succeeded,
            on_failed=self._refused,
        )

    def _google_failed(self, error: Exception) -> None:
        self._google.setEnabled(True)
        self._google.setText("Continue with Google")
        self._google_note.setText(getattr(error, "message", str(error)))
        self._google_note.setVisible(True)
        self.fit()

    # ------------------------------------------------- without an account

    def _chose_without(self) -> None:
        self.choice = WITHOUT
        self.reject()

    def reject(self) -> None:
        # Escape and the close button mean the same as the button: carry on
        # without one. They have still been asked.
        self.choice = WITHOUT
        super().reject()

    # ---------------------------------------------------------- validation

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self._server.text().strip():
            problems.append("Enter the address of your PULSE server.")
        if self._mode == GOOGLE_PROFILE:
            # Google has supplied the identity; only the age is outstanding.
            if self._age() < self._minimum_age():
                problems.append(
                    f"Accounts on this server are for ages "
                    f"{self._minimum_age()} and over. PULSE still works on "
                    "this computer without one."
                )
            elif self._age() < self._consent_age() and "@" not in self._guardian.text():
                problems.append("Enter a parent or guardian's email address.")
            return problems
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
                    f"Accounts on this server are for ages "
                    f"{self._minimum_age()} and over. PULSE still works on "
                    "this computer without one: everything is there, it just "
                    "stays on this machine."
                )
            elif self._age() < self._consent_age() and "@" not in self._guardian.text():
                problems.append("Enter a parent or guardian's email address.")
        return problems

    # -------------------------------------------------------------- submit

    def _try_accept(self) -> None:
        problems = self.validate()
        if problems:
            self.show_message(problems[0])
            return
        if self._worker.busy:
            return
        if self._mode == GOOGLE_PROFILE:
            self._finish_google()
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
            else (
                "Finish"
                if self._mode == GOOGLE_PROFILE
                else ("Create account" if self._mode == CREATE else "Sign in")
            )
        )
        if working:
            self.clear_message()

    def _succeeded(self, answer: dict[str, Any]) -> None:
        self.outcome = answer
        self.choice = self._mode
        self._set_working(False)
        self.accept()

    def _refused(self, error: Exception) -> None:
        self._set_working(False)
        if getattr(error, "code", "") == "email_taken":
            self._apply_mode(SIGN_IN)
        self.show_message(getattr(error, "message", str(error)))
