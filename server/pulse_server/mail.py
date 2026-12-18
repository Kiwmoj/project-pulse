"""Sending the three emails this server needs to send.

Confirm your address, reset your password, and - the one that matters most -
ask a parent or guardian to approve a child's account.

Two senders. :class:`SmtpMailer` talks to a real provider. :class:`LogMailer`
writes the message to the log instead and is what runs when no SMTP host is
configured, so the whole flow can be walked through on a laptop without an
email account. The log sender is refused outside development, because a
production server that silently drops the consent email would leave accounts
that can never be approved and nobody would know.
"""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from pulse_server.accounts import LinkRequest
from pulse_server.config import Settings


@dataclass(frozen=True, slots=True)
class Message:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, message: Message) -> None: ...


def compose(link: LinkRequest, settings: Settings) -> Message:
    """Write the email for one link request."""
    url = settings.link(f"{link.path}?token={link.token}")
    name = link.account.display_name

    if link.purpose == "verify_email":
        return Message(
            to=link.address,
            subject="Confirm your PULSE account",
            body=(
                f"Hello {name},\n\n"
                "Confirm this email address to finish setting up your PULSE "
                "account:\n\n"
                f"    {url}\n\n"
                "The link works for seven days. If you did not create a PULSE "
                "account, ignore this message - nothing happens until the link "
                "is used.\n\n"
                "PULSE keeps your training records on your own computer. The "
                "account exists so you can sign in on a second computer and "
                "find them there.\n"
            ),
        )

    if link.purpose == "reset_password":
        return Message(
            to=link.address,
            subject="Reset your PULSE password",
            body=(
                f"Hello {name},\n\n"
                "Somebody asked to reset the password on this PULSE account. "
                "If it was you, set a new one here:\n\n"
                f"    {url}\n\n"
                "The link works for two hours and can only be used once. "
                "Using it signs the account out everywhere.\n\n"
                "If it was not you, ignore this message. The password has not "
                "changed and nobody has been signed in.\n"
            ),
        )

    if link.purpose == "guardian_consent":
        return Message(
            to=link.address,
            subject=f"Approve a PULSE account for {name}",
            body=(
                "Hello,\n\n"
                f"{name} has set up an account on PULSE and gave this address "
                "as a parent or guardian. Because they are under "
                f"{settings.consent_age}, the account does nothing until you "
                "approve it.\n\n"
                f"    {url}\n\n"
                "What you are approving:\n\n"
                "  * PULSE is a training and study planner. It runs on "
                f"{name}'s own computer and keeps their records in a file "
                "there.\n"
                "  * With an approved account, a copy of those records is also "
                "kept on this server so they can sign in on a second computer "
                "and find their work.\n"
                f"  * The account holds their email address, the name they "
                "chose, and the year they were born. Not a full date of birth, "
                "not an address, not a phone number.\n"
                "  * The application also reports how it is being used - which "
                "screens, how fast they draw, and errors - so it can be fixed "
                "when it breaks. These reports carry no diary entries, no "
                "notes and no personal details, and can be turned off in the "
                "application's settings at any time.\n"
                "  * There are no public leaderboards and nothing is shared "
                "with other students.\n\n"
                "You can withdraw approval later, which stops the copying and "
                "signs the account out. Their records on their own computer "
                "are never touched by anything you do here.\n\n"
                "If you were not expecting this, ignore it. Nothing starts "
                "until the link is used.\n"
            ),
        )

    raise ValueError(f"No email is written for {link.purpose!r}")


class FolderMailer:
    """Write each message into a folder as a plain text file.

    For a server running on your own machine. The confirmation and consent
    links are in the file; open it and click. Nothing is sent anywhere, which
    is why the configuration refuses this for a server other people can reach.
    """

    def __init__(self, folder, logger) -> None:
        self._folder = folder
        self._logger = logger

    def send(self, message: Message) -> None:
        import datetime
        import re

        self._folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = re.sub(r"[^a-z0-9]+", "-", message.subject.lower()).strip("-")[:40]
        path = self._folder / f"{stamp}-{slug}.txt"
        path.write_text(
            f"To: {message.to}\nSubject: {message.subject}\n\n{message.body}",
            encoding="utf-8",
        )
        self._logger.info("Email written to %s", path)


class LogMailer:
    """Write the message to the log. Development only."""

    def __init__(self, logger) -> None:
        self._logger = logger

    def send(self, message: Message) -> None:
        self._logger.info(
            "Email not sent (no SMTP configured). To: %s | Subject: %s\n%s",
            message.to,
            message.subject,
            message.body,
        )


class SmtpMailer:
    """Send through a real SMTP provider."""

    def __init__(self, settings: Settings, logger) -> None:
        self._settings = settings
        self._logger = logger

    def send(self, message: Message) -> None:
        settings = self._settings
        envelope = EmailMessage()
        envelope["From"] = settings.smtp_sender or ""
        envelope["To"] = message.to
        envelope["Subject"] = message.subject
        envelope.set_content(message.body)

        context = ssl.create_default_context()
        with smtplib.SMTP(settings.smtp_host or "", settings.smtp_port, timeout=20) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls(context=context)
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(envelope)
        # The address is deliberately not logged: a log full of student email
        # addresses is a breach waiting for somebody to read it.
        self._logger.info("Sent %r email", message.subject)


def build_mailer(settings: Settings, logger) -> Mailer:
    if settings.smtp_host and settings.smtp_sender:
        return SmtpMailer(settings, logger)
    if settings.mail_dir is not None:
        return FolderMailer(settings.mail_dir, logger)
    if not settings.dev_mode:
        raise RuntimeError(
            "No SMTP host is configured, so this server cannot send the "
            "address-confirmation and guardian-consent emails that accounts "
            "depend on.\n\n"
            "Set PULSE_SMTP_HOST and PULSE_SMTP_SENDER. For a server only you "
            "use, on 127.0.0.1, set PULSE_MAIL_DIR instead and the emails are "
            "written there as files you can open."
        )
    return LogMailer(logger)
