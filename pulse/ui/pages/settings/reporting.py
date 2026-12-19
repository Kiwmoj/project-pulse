"""Usage reports about PULSE itself, and the switch that stops them."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QPushButton, QWidget

from pulse.services.account_service import AccountService
from pulse.services.remote import RemoteClient, RemoteError
from pulse.services.telemetry_service import TelemetryService
from pulse.ui.dialogs.confirm import confirm
from pulse.ui.dialogs.feedback_dialog import FeedbackDialog
from pulse.ui.dialogs.reporting_notice import ReportingNotice
from pulse.ui.pages.settings.shared import say, status_label
from pulse.ui.theme.theme_manager import ThemeManager
from pulse.ui.widgets.card import Card
from pulse.ui.widgets.flow_row import FlowRow
from pulse.ui.widgets.labels import secondary
from pulse.ui.work import Worker

#: Both of these travel to the account's server. PULSE provides no server, so
#: until there is an account there is no address to send them to.
NOWHERE_TO_SEND = (
    "Feedback goes to the server your account is on, and this copy has no "
    "account. Sign in first and the message has somewhere to arrive."
)
NOTHING_TO_ERASE = (
    "Nothing has been sent from this copy - it has no account, so there is no "
    "server holding anything to erase."
)


class ReportingCard(Card):
    """What gets sent about the application, and the controls over it."""

    def __init__(
        self,
        theme: ThemeManager,
        telemetry: TelemetryService,
        *,
        accounts: AccountService | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "Reports about PULSE itself",
            "What gets sent, and the switch that stops it",
            theme=theme,
            icon_name="inbox",
            parent=parent,
        )
        self.theme = theme
        self._telemetry = telemetry
        self._accounts = accounts
        self._worker = Worker(self)

        self.add_widget(
            secondary(
                "PULSE can send a short report about how the application is "
                "behaving - which screens you open, how fast they draw, and "
                "where it fails - so the people building it find out when it "
                "breaks. It never sends anything you have written, your name, "
                "your email address, or your records themselves.",
                parent=self,
                wrap=True,
            )
        )

        self._box = QCheckBox("Send reports about PULSE automatically", self)
        self._box.setCursor(Qt.CursorShape.PointingHandCursor)
        self._box.toggled.connect(self._toggled)
        self.add_widget(self._box)

        self._status = status_label(self, wrap=True)
        self.add_widget(self._status)

        row = FlowRow(horizontal_spacing=8, vertical_spacing=8, parent=self)
        read = QPushButton("Read what is sent", self)
        read.setObjectName("GhostButton")
        read.setCursor(Qt.CursorShape.PointingHandCursor)
        read.clicked.connect(self.show_notice)

        feedback = QPushButton("Send feedback", self)
        feedback.setObjectName("GhostButton")
        feedback.setCursor(Qt.CursorShape.PointingHandCursor)
        feedback.clicked.connect(self.open_feedback)

        forget = QPushButton("Erase what this copy has sent", self)
        forget.setObjectName("GhostButton")
        forget.setCursor(Qt.CursorShape.PointingHandCursor)
        forget.setToolTip(
            "Asks the server to delete every report this installation has ever "
            "sent, and replaces this copy's id."
        )
        forget.clicked.connect(self.forget_reports)
        row.add_widgets([read, feedback, forget])
        self.add_widget(row)

        self.refresh()

    def refresh(self) -> None:
        state = self._telemetry.state()
        self._box.blockSignals(True)
        self._box.setChecked(state.collecting)
        self._box.blockSignals(False)
        if not state.notice_seen:
            say(
                self._status,
                "Nothing has been collected yet. PULSE will ask before it "
                "starts.",
            )
        elif state.enabled:
            waiting = state.queued
            say(
                self._status,
                f"On. This copy is {state.install_id}."
                + (f" {waiting} report(s) waiting to be sent." if waiting else ""),
            )
        else:
            say(self._status, "Off. Nothing is being collected or sent.")

    def _toggled(self, on: bool) -> None:
        if on and not self._telemetry.notice_seen():
            self.show_notice()
            self.refresh()
            return
        self._telemetry.set_enabled(on)
        self.refresh()

    def show_notice(self) -> None:
        dialog = ReportingNotice(self.theme, parent=self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            self._telemetry.record_notice_shown(enabled=dialog.enabled)
        self.refresh()

    # ------------------------------------------------------------- sending

    def _client(self) -> RemoteClient | None:
        """A client for the account's server, or None when there is no server.

        None is not a failure to report. Feedback and the erase request both
        travel to whichever server the account lives on, so with no account
        there is no address to send them to and the callers say so.
        """
        if self._accounts is None:
            return None
        address = self._accounts.server_url()
        if not address:
            return None
        return RemoteClient(address)

    def open_feedback(self) -> None:
        client = self._client()
        if client is None:
            say(self._status, NOWHERE_TO_SEND)
            return
        token = None
        if self._accounts is not None and self._accounts.signed_in():
            try:
                token = self._accounts.access_token()
            except RemoteError:
                token = None
        dialog = FeedbackDialog(
            self.theme, self._telemetry, client, token=token, parent=self
        )
        if dialog.exec() == dialog.DialogCode.Accepted and dialog.sent:
            say(self._status, "Thank you - your message has been sent.")

    def forget_reports(self) -> None:
        client = self._client()
        if client is None:
            # Nothing has left this computer, so there is nothing on a server
            # to erase. Saying that is kinder than a button that does nothing.
            say(self._status, NOTHING_TO_ERASE)
            return
        if not confirm(
            self.theme,
            title="Erase the reports from this copy?",
            question=(
                "The server will delete every usage report and every message "
                "this installation has sent, and this copy will get a new id so "
                "nothing sent afterwards can be joined to it. Your records on "
                "this computer are not touched."
            ),
            confirm_text="Erase them",
            parent=self,
        ):
            return
        say(self._status, "Asking the server to erase them…")
        telemetry = self._telemetry

        def work() -> dict:
            answer = telemetry.forget_everything_sent(client)
            telemetry.reset_install_id()
            return answer

        self._worker.run(
            work,
            on_done=lambda answer: (
                say(
                    self._status,
                    f"Erased {answer.get('removed', 0)} report(s). "
                    "This copy now has a new id.",
                ),
                self.refresh(),
            ),
            on_failed=lambda error: say(
                self._status,
                f"{getattr(error, 'message', str(error))} Nothing was erased.",
            ),
        )
