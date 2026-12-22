"""A small window for the one piece of setup that makes sign-up work.

Sign-up needs the server to send two emails: the address confirmation and,
for a student under the consent age, the guardian's approval. Until Gmail is
configured the server writes those emails to a folder on this computer, where
nobody else can open them. This window fills in the Gmail settings in
%USERPROFILE%\\PulseServer\\.env and can send a test message, so the password
is typed into a box rather than into a text file.

    python -m pulse_server.mail_setup

What it will not do: print the App Password, put it on the command line, or
leave a copy anywhere but the settings file. Before it changes the file it
writes a timestamped backup beside it, because that file also holds the
signing key.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.parse
from datetime import datetime
from pathlib import Path

DEFAULT_SETTINGS = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "PulseServer" / ".env"

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = "587"
SMTP_TLS = "1"

_SETTING = re.compile(r"^\s*#?\s*(PULSE_[A-Z_]+)\s*=")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SetupError(Exception):
    """Something the person can fix by changing what they typed."""


def parse_settings(text: str) -> dict[str, str]:
    """The active (uncommented) settings, read the way the launcher reads them."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        name, value = trimmed.split("=", 1)
        values[name.strip()] = value.strip()
    return values


def _compact(app_password: str) -> str:
    """The password with every space, tab, non-breaking space and invisible
    character taken out. A value copied from a web page often carries a
    non-breaking space, which a plain replace(" ", "") misses."""
    return "".join(
        ch for ch in app_password
        if not ch.isspace() and unicodedata.category(ch) != "Cf"
    )


def check_inputs(gmail: str, app_password: str, public_address: str) -> None:
    if not _EMAIL.match(gmail):
        raise SetupError("The Gmail address does not look like an email address.")
    # Google's App Passwords are 16 plain letters, usually shown in four
    # groups of four. Anything else is almost certainly the wrong thing: a
    # normal Google password, or a paste that lost characters. Gmail then
    # hangs up on the login rather than saying so, which is the failure this
    # check exists to catch before it is saved.
    compact = _compact(app_password)
    if len(compact) != 16 or not compact.isalpha():
        raise SetupError(
            "That is not an App Password. Google's are 16 letters, usually shown "
            "as four groups of four. A normal Google password will not work here."
        )
    parsed = urllib.parse.urlparse(public_address)
    if parsed.scheme != "https" or not parsed.netloc:
        raise SetupError(
            "The public address must start with https:// and be the address "
            "people will open, for example https://your-tunnel.example.com."
        )


def rewrite_settings(text: str, *, gmail: str, app_password: str, public_address: str) -> str:
    """The settings file with Gmail and the public address filled in.

    Lines that are not about mail or the public address are kept exactly as
    they were, comments included. The folder setting is removed: the server
    refuses to run with it once the address is public.
    """
    check_inputs(gmail, app_password, public_address)
    wanted = {
        "PULSE_BASE_URL": public_address,
        "PULSE_SMTP_HOST": SMTP_HOST,
        "PULSE_SMTP_PORT": SMTP_PORT,
        "PULSE_SMTP_TLS": SMTP_TLS,
        "PULSE_SMTP_USER": gmail,
        "PULSE_SMTP_PASSWORD": _compact(app_password),
        "PULSE_SMTP_SENDER": gmail,
    }
    out: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        match = _SETTING.match(line)
        if match and match.group(1) == "PULSE_MAIL_DIR":
            continue
        if match and match.group(1) in wanted:
            name = match.group(1)
            out.append(f"{name}={wanted[name]}")
            seen.add(name)
            continue
        out.append(line)
    for name, value in wanted.items():
        if name not in seen:
            out.append(f"{name}={value}")
    return "\n".join(out) + "\n"


def save(path: Path, *, gmail: str, app_password: str, public_address: str) -> Path:
    """Back the file up, then write the new settings. Returns the backup path."""
    if not path.exists():
        raise SetupError(f"There is no settings file at {path}. See docs/deploying.md.")
    original = path.read_text(encoding="utf-8")
    new = rewrite_settings(
        original, gmail=gmail, app_password=app_password, public_address=public_address
    )
    backup = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, backup)
    path.write_text(new, encoding="utf-8")
    return backup


def send_test(path: Path, address: str, *, server_dir: Path) -> str:
    """Run the server's own --test-email with the settings file's values.

    The values go in the child's environment, not on its command line, so they
    do not show up in a process listing.
    """
    if not path.exists():
        raise SetupError(f"There is no settings file at {path}.")
    env = dict(os.environ)
    env.update(parse_settings(path.read_text(encoding="utf-8")))
    result = subprocess.run(
        [sys.executable, "-m", "pulse_server", "--test-email", address],
        cwd=str(server_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    output = (result.stdout + result.stderr).strip()
    password = parse_settings(path.read_text(encoding="utf-8")).get("PULSE_SMTP_PASSWORD", "")
    if password:
        output = output.replace(password, "<hidden>")
    if result.returncode != 0:
        raise SetupError(output or "The test did not send, and the server gave no reason.")
    return output or "Sent."


def main() -> int:
    import tkinter as tk
    from tkinter import messagebox, ttk

    server_dir = Path(__file__).resolve().parent.parent
    settings = DEFAULT_SETTINGS
    current = {}
    if settings.exists():
        current = parse_settings(settings.read_text(encoding="utf-8"))

    root = tk.Tk()
    root.title("PULSE - email for sign-up")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=18)
    frame.grid()

    ttk.Label(
        frame,
        text=(
            "Sign-up emails are sent through a Gmail account.\n"
            "Google needs an App Password for this, not your normal password.\n"
            "Create one at myaccount.google.com > Security > App passwords\n"
            "(2-Step Verification must be on first)."
        ),
        justify="left",
    ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

    gmail_var = tk.StringVar(value=current.get("PULSE_SMTP_USER", ""))
    password_var = tk.StringVar()
    public_var = tk.StringVar(value=current.get("PULSE_BASE_URL", ""))
    test_var = tk.StringVar(value=current.get("PULSE_SMTP_USER", ""))

    fields = [
        ("Gmail address", gmail_var, None),
        ("App Password", password_var, "*"),
        ("Public address (https://...)", public_var, None),
    ]
    for row, (label, var, show) in enumerate(fields, start=1):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
        entry = ttk.Entry(frame, textvariable=var, width=44, show=show or "")
        entry.grid(row=row, column=1, sticky="we", pady=4, padx=(10, 0))

    status = tk.Text(frame, height=7, width=60, wrap="word", state="disabled")
    status.grid(row=6, column=0, columnspan=2, sticky="we", pady=(12, 8))

    def say(text: str) -> None:
        status.configure(state="normal")
        status.delete("1.0", "end")
        status.insert("1.0", text)
        status.configure(state="disabled")

    def on_save() -> None:
        try:
            backup = save(
                settings,
                gmail=gmail_var.get().strip(),
                app_password=password_var.get(),
                public_address=public_var.get().strip(),
            )
        except SetupError as exc:
            say(str(exc))
            return
        except OSError as exc:
            say(f"The settings file could not be written: {exc}")
            return
        password_var.set("")
        say(
            "Saved. The server reads these settings when it starts, so restart it "
            "(Ctrl-C in its window, then run deploy\\run-local-server.ps1 again).\n\n"
            f"A backup of the old file is at:\n{backup}"
        )

    def on_test() -> None:
        address = test_var.get().strip()
        if not _EMAIL.match(address):
            say("Type the address to send the test to.")
            return
        say("Sending... this can take half a minute.")
        root.update_idletasks()
        try:
            result = send_test(settings, address, server_dir=server_dir)
        except SetupError as exc:
            say(f"It did not send.\n\n{exc}")
            return
        except subprocess.TimeoutExpired:
            say("It did not send: no answer from Gmail within 90 seconds.")
            return
        say(f"Sent to {address}.\n\n{result}")

    buttons = ttk.Frame(frame)
    buttons.grid(row=7, column=0, columnspan=2, sticky="we")
    ttk.Button(buttons, text="Save settings", command=on_save).pack(side="left")
    ttk.Label(buttons, text="   Test to:").pack(side="left")
    ttk.Entry(buttons, textvariable=test_var, width=26).pack(side="left", padx=4)
    ttk.Button(buttons, text="Send test", command=on_test).pack(side="left")

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
