"""How the emails get out, and the case where there is nobody to post to.

A PULSE server that cannot send email is a server where no account ever
works: the confirmation link never arrives, so nothing syncs, and under-16
accounts wait forever for a guardian who was never written to. The server
refuses to start rather than let that be discovered later.

That is right for a server other people use and wrong for one you run for
yourself on your own machine, where requiring an SMTP account is a wall with
nothing behind it. Hence the folder.
"""

from __future__ import annotations

import logging

import pytest

from pulse_server.accounts import LinkRequest
from pulse_server.config import ConfigError, generate_secret, load_settings
from pulse_server.mail import FolderMailer, LogMailer, SmtpMailer, build_mailer, compose
from pulse_server.storage import Account

LOGGER = logging.getLogger("test")

LOCAL = {
    "PULSE_SECRET_KEY": generate_secret(),
    "PULSE_BASE_URL": "http://127.0.0.1:8000",
    "PULSE_SERVER_DATA": "/data",
}
PUBLIC = {**LOCAL, "PULSE_BASE_URL": "https://pulse.example.com"}


def an_account() -> Account:
    return Account(
        id=1, email="sam@school.test", password_hash="x", display_name="Sam",
        birth_year=2009, status="active", email_verified_at=None,
        guardian_email=None, guardian_consent_at=None,
        created_at="2026-01-01", last_seen_at=None,
    )


class TestChoosingTheMailer:
    def test_smtp_wins_when_configured(self, tmp_path):
        settings = load_settings(
            environ={
                **PUBLIC,
                "PULSE_SMTP_HOST": "smtp.example.com",
                "PULSE_SMTP_SENDER": "pulse@example.com",
            }
        )
        assert isinstance(build_mailer(settings, LOGGER), SmtpMailer)

    def test_a_folder_serves_a_server_on_your_own_machine(self, tmp_path):
        settings = load_settings(
            environ={**LOCAL, "PULSE_MAIL_DIR": str(tmp_path)}
        )
        assert isinstance(build_mailer(settings, LOGGER), FolderMailer)
        assert settings.can_send_email is True
        assert settings.dev_mode is False

    def test_development_falls_back_to_the_log(self):
        settings = load_settings(environ={"PULSE_DEV_MODE": "1"})
        assert isinstance(build_mailer(settings, LOGGER), LogMailer)

    def test_production_with_no_way_to_send_refuses(self):
        settings = load_settings(environ=dict(PUBLIC))
        with pytest.raises(RuntimeError, match="PULSE_SMTP_HOST"):
            build_mailer(settings, LOGGER)

    def test_the_refusal_mentions_the_folder_option(self):
        settings = load_settings(environ=dict(PUBLIC))
        with pytest.raises(RuntimeError, match="PULSE_MAIL_DIR"):
            build_mailer(settings, LOGGER)


class TestTheFolderIsOnlyForYourself:
    def test_a_public_server_may_not_write_emails_to_a_folder(self, tmp_path):
        """They would land on the operator's disk and reach nobody."""
        with pytest.raises(ConfigError, match="never arrive"):
            load_settings(environ={**PUBLIC, "PULSE_MAIL_DIR": str(tmp_path)})

    def test_the_refusal_names_the_address_that_caused_it(self, tmp_path):
        with pytest.raises(ConfigError, match="pulse.example.com"):
            load_settings(environ={**PUBLIC, "PULSE_MAIL_DIR": str(tmp_path)})

    def test_development_may_do_as_it_likes(self, tmp_path):
        settings = load_settings(
            environ={"PULSE_DEV_MODE": "1", "PULSE_MAIL_DIR": str(tmp_path)}
        )
        assert settings.mail_dir is not None


class TestWritingTheFile:
    def test_the_message_lands_as_a_readable_file(self, tmp_path):
        settings = load_settings(environ={**LOCAL, "PULSE_MAIL_DIR": str(tmp_path)})
        mailer = FolderMailer(tmp_path, LOGGER)
        link = LinkRequest(
            purpose="verify_email", token="a-token",
            address="sam@school.test", account=an_account(),
        )
        mailer.send(compose(link, settings))

        written = list(tmp_path.glob("*.txt"))
        assert len(written) == 1
        text = written[0].read_text(encoding="utf-8")
        assert "To: sam@school.test" in text
        assert "Confirm your PULSE account" in text
        assert "a-token" in text, "the link has to be in the file, or it is useless"

    def test_the_folder_is_created_if_it_does_not_exist(self, tmp_path):
        settings = load_settings(environ={**LOCAL, "PULSE_MAIL_DIR": str(tmp_path)})
        folder = tmp_path / "not" / "there" / "yet"
        FolderMailer(folder, LOGGER).send(
            compose(
                LinkRequest("verify_email", "t", "sam@school.test", an_account()),
                settings,
            )
        )
        assert list(folder.glob("*.txt"))

    def test_two_messages_do_not_overwrite_each_other(self, tmp_path):
        settings = load_settings(environ={**LOCAL, "PULSE_MAIL_DIR": str(tmp_path)})
        mailer = FolderMailer(tmp_path, LOGGER)
        for purpose in ("verify_email", "reset_password"):
            mailer.send(
                compose(
                    LinkRequest(purpose, "t", "sam@school.test", an_account()), settings
                )
            )
        assert len(list(tmp_path.glob("*.txt"))) == 2
