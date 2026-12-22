"""The mail setup window's settings logic.

The window itself is not tested here: it is a thin layer over these
functions, and everything that could go wrong with the file - losing a line,
leaving the folder setting on, writing a password somewhere it should not be -
happens in them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pulse_server import mail_setup
from pulse_server.mail_setup import SetupError

GMAIL = "student.server@gmail.com"
APP_PASSWORD = "abcd efgh ijkl mnop"
PUBLIC = "https://rearview-steadily-sandy.ngrok-free.dev"

EXISTING = """# PULSE account server
PULSE_SECRET_KEY=not-a-real-key-for-tests-0123456789abcdef
PULSE_ADMIN_TOKEN=not-a-real-token-for-tests
PULSE_BASE_URL=http://127.0.0.1:8000
PULSE_SERVER_DATA=C:/Users/someone/PulseServer
PULSE_MAIL_DIR=C:/Users/someone/PulseServer/mail

# PULSE_SMTP_HOST=smtp.gmail.com
# PULSE_SMTP_PORT=587
# PULSE_SMTP_TLS=1
# PULSE_SMTP_USER=
# PULSE_SMTP_PASSWORD=
# PULSE_SMTP_SENDER=
"""


def rewrite(text: str = EXISTING, **overrides) -> str:
    args = {"gmail": GMAIL, "app_password": APP_PASSWORD, "public_address": PUBLIC}
    args.update(overrides)
    return mail_setup.rewrite_settings(text, **args)


class TestWhatItWrites:
    def test_the_folder_setting_is_removed(self) -> None:
        assert "PULSE_MAIL_DIR" not in rewrite()

    def test_the_public_address_replaces_the_loopback_one(self) -> None:
        settings = mail_setup.parse_settings(rewrite())
        assert settings["PULSE_BASE_URL"] == PUBLIC

    def test_the_smtp_settings_are_live_not_commented(self) -> None:
        settings = mail_setup.parse_settings(rewrite())
        assert settings["PULSE_SMTP_HOST"] == "smtp.gmail.com"
        assert settings["PULSE_SMTP_PORT"] == "587"
        assert settings["PULSE_SMTP_TLS"] == "1"
        assert settings["PULSE_SMTP_USER"] == GMAIL
        assert settings["PULSE_SMTP_SENDER"] == GMAIL

    def test_the_password_has_its_spaces_removed(self) -> None:
        settings = mail_setup.parse_settings(rewrite())
        assert settings["PULSE_SMTP_PASSWORD"] == "abcdefghijklmnop"

    def test_everything_else_is_kept_exactly(self) -> None:
        out = rewrite()
        for line in (
            "PULSE_SECRET_KEY=not-a-real-key-for-tests-0123456789abcdef",
            "PULSE_ADMIN_TOKEN=not-a-real-token-for-tests",
            "PULSE_SERVER_DATA=C:/Users/someone/PulseServer",
            "# PULSE account server",
        ):
            assert line in out.splitlines()

    def test_a_missing_setting_is_added(self) -> None:
        out = rewrite("PULSE_SECRET_KEY=x\n")
        settings = mail_setup.parse_settings(out)
        assert settings["PULSE_BASE_URL"] == PUBLIC
        assert settings["PULSE_SMTP_PASSWORD"] == "abcdefghijklmnop"

    def test_running_it_twice_changes_nothing_more(self) -> None:
        once = rewrite()
        assert rewrite(once) == once

    def test_the_password_is_written_only_as_the_setting(self) -> None:
        out = rewrite()
        assert out.count("abcdefghijklmnop") == 1


class TestWhatItRefuses:
    def test_a_plain_http_public_address_is_refused(self) -> None:
        with pytest.raises(SetupError, match="https://"):
            rewrite(public_address="http://example.com")

    def test_the_loopback_address_is_refused_as_public(self) -> None:
        with pytest.raises(SetupError, match="https://"):
            rewrite(public_address="http://127.0.0.1:8000")

    def test_a_bad_gmail_address_is_refused(self) -> None:
        with pytest.raises(SetupError, match="Gmail address"):
            rewrite(gmail="not an address")

    def test_a_short_password_is_refused(self) -> None:
        with pytest.raises(SetupError, match="not an App Password"):
            rewrite(app_password="abc")

    def test_a_password_with_digits_is_refused(self) -> None:
        """What a normal Google password usually looks like, and what made the
        last attempt hang up on Gmail: ten characters, not sixteen letters."""
        with pytest.raises(SetupError, match="not an App Password"):
            rewrite(app_password="Tr0ub4dor&3")

    def test_a_copied_password_with_invisible_characters_is_accepted(self) -> None:
        """Copying from a web page can bring a non-breaking space or a
        zero-width space along. Neither is part of the password."""
        pasted = "abcd\u00a0efgh\u200bijkl mnop"
        assert "PULSE_SMTP_PASSWORD=abcdefghijklmnop" in rewrite(app_password=pasted)

    def test_sixteen_letters_in_groups_is_accepted(self) -> None:
        assert "PULSE_SMTP_PASSWORD=abcdefghijklmnop" in rewrite(
            app_password="abcd efgh ijkl mnop"
        )


class TestSavingKeepsABackup:
    def test_the_old_file_is_kept_beside_the_new_one(self, tmp_path: Path) -> None:
        path = tmp_path / ".env"
        path.write_text(EXISTING, encoding="utf-8")
        backup = mail_setup.save(
            path, gmail=GMAIL, app_password=APP_PASSWORD, public_address=PUBLIC
        )
        assert backup.parent == tmp_path
        assert backup.read_text(encoding="utf-8") == EXISTING
        assert "PULSE_MAIL_DIR" not in path.read_text(encoding="utf-8")

    def test_a_refused_save_leaves_the_file_alone(self, tmp_path: Path) -> None:
        path = tmp_path / ".env"
        path.write_text(EXISTING, encoding="utf-8")
        with pytest.raises(SetupError):
            mail_setup.save(
                path, gmail=GMAIL, app_password=APP_PASSWORD,
                public_address="http://example.com",
            )
        assert path.read_text(encoding="utf-8") == EXISTING
        assert list(tmp_path.glob("*.bak-*")) == []

    def test_no_file_is_a_plain_message_not_a_traceback(self, tmp_path: Path) -> None:
        with pytest.raises(SetupError, match="no settings file"):
            mail_setup.save(
                tmp_path / "missing.env", gmail=GMAIL,
                app_password=APP_PASSWORD, public_address=PUBLIC,
            )


class TestTheTestSend:
    def test_no_file_is_a_plain_message(self, tmp_path: Path) -> None:
        with pytest.raises(SetupError, match="no settings file"):
            mail_setup.send_test(
                tmp_path / "missing.env", GMAIL, server_dir=tmp_path
            )
