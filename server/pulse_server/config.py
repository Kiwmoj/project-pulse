"""Server configuration, read from the environment.

Every value that differs between a laptop and a real deployment lives here,
and nothing secret is ever written into the repository. The rule the rest of
the server relies on: :func:`load_settings` refuses to return a configuration
that would be unsafe in production rather than quietly substituting a default.
A server that will not start is a problem you find once; a server running on a
development signing key is a problem you find when somebody forges a token.
"""

from __future__ import annotations

import os
import secrets
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

# Registration is refused below this age. 13 is the floor set by COPPA in the
# United States for collecting personal information without verifiable
# parental consent.
DEFAULT_MIN_AGE = 13

# Between the minimum age and this one, an account is created but stays
# unconfirmed until a guardian approves it. 16 is the GDPR default; member
# states may set it as low as 13, so the operator can lower it.
DEFAULT_CONSENT_AGE = 16

DEV_SECRET = "development-only-not-a-real-secret"

#: Places a container's filesystem is wiped from on every redeploy, restart or
#: scale-to-zero. A SQLite database here is not storage, it is a cache that
#: happens to hold people's accounts.
EPHEMERAL_HINTS = ("/tmp", "/var/tmp", "/app", "/srv", "/opt/render/project", "/workspace")


class ConfigError(RuntimeError):
    """The environment does not describe a server that can safely run."""


def _flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


#: Addresses where plain HTTP is genuinely safe, because the traffic never
#: reaches a network. Matched on the parsed hostname, so a name that merely
#: begins with one of these - http://127.0.0.1.example.com - does not qualify.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _is_loopback(url: str) -> bool:
    """Whether a URL points at this machine and nowhere else."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").strip("[]").lower()
    return parsed.scheme == "http" and host in LOOPBACK_HOSTS


def _integer(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, not {raw!r}") from exc


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything the server needs to know about where it is running."""

    secret_key: str
    database_path: Path
    base_url: str
    dev_mode: bool
    access_token_minutes: int
    refresh_token_days: int
    min_age: int
    consent_age: int
    registration_open: bool
    accept_telemetry: bool
    #: Whether to serve the phone web client at /app. On by default: a
    #: server with no client is of no use to a student with a phone. Turn
    #: it off where the server is meant to answer the desktop application
    #: and nothing else, which is one fewer sign-in form on the open web.
    serve_web_app: bool
    smtp_host: str | None
    smtp_port: int
    smtp_user: str | None
    smtp_password: str | None = field(repr=False, default=None)
    smtp_sender: str | None = None
    smtp_use_tls: bool = True
    host: str = "127.0.0.1"
    port: int = 8000
    behind_proxy: bool = False
    allow_ephemeral_storage: bool = False
    #: Write the emails to this folder instead of sending them. For a server
    #: on your own machine, where there is nobody to post to but you.
    mail_dir: Path | None = None
    #: Google sign-in. Both live only on the server; the desktop application
    #: ships neither, which is the point of doing this server-side.
    google_client_id: str | None = None
    google_client_secret: str | None = field(repr=False, default=None)

    @property
    def can_send_email(self) -> bool:
        """Whether a confirmation link can reach somebody at all."""
        return bool(self.smtp_host and self.smtp_sender) or self.mail_dir is not None

    @property
    def is_loopback(self) -> bool:
        return _is_loopback(self.base_url)

    @property
    def google_sign_in_ready(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_redirect_uri(self) -> str:
        """Must match a redirect URI registered in the Google console exactly."""
        return self.link("/auth/google/callback")

    def link(self, path: str) -> str:
        """Absolute URL for a link that goes out in an email."""
        return f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"


def load_settings(*, environ: dict[str, str] | None = None) -> Settings:
    """Build settings from the environment, refusing unsafe combinations."""
    env = os.environ if environ is None else environ
    previous = dict(os.environ)
    if environ is not None:
        os.environ.clear()
        os.environ.update(environ)
    try:
        dev_mode = _flag("PULSE_DEV_MODE")
        secret = env.get("PULSE_SECRET_KEY", "").strip()

        if not secret:
            if not dev_mode:
                raise ConfigError(
                    "PULSE_SECRET_KEY is not set. Generate one with\n"
                    "    python -c \"import secrets; print(secrets.token_urlsafe(48))\"\n"
                    "and set it in the environment. Without it every access "
                    "token this server issues could be forged by anyone who "
                    "reads the source."
                )
            secret = DEV_SECRET
        if not dev_mode and secret == DEV_SECRET:
            raise ConfigError(
                "PULSE_SECRET_KEY is still the development placeholder. "
                "Set a real one before running outside development."
            )
        if not dev_mode and len(secret) < 32:
            raise ConfigError(
                f"PULSE_SECRET_KEY is only {len(secret)} characters. Use at "
                "least 32 so it cannot be guessed."
            )

        base_url = env.get("PULSE_BASE_URL", "http://127.0.0.1:8000").strip()
        if not dev_mode and not base_url.startswith("https://"):
            if not _is_loopback(base_url):
                raise ConfigError(
                    f"PULSE_BASE_URL is {base_url!r}. Outside development it "
                    "must be an https:// address: tokens and passwords travel "
                    "over it.\n\n"
                    "The exception is the loopback address - http://127.0.0.1 "
                    "or http://localhost - where the traffic never leaves the "
                    "machine and there is nothing between the two ends to "
                    "intercept."
                )

        # Writing the emails to a folder is a reasonable thing to do for a
        # server on your own machine: there is nobody to post to but you, and
        # requiring an SMTP account to use PULSE by yourself is a wall with
        # nothing behind it. It is not reasonable for a server other people
        # use, where a confirmation link that lands in a folder on somebody
        # else's computer reaches nobody - so it is only allowed on loopback.
        raw_mail_dir = env.get("PULSE_MAIL_DIR", "").strip()
        mail_dir = Path(raw_mail_dir) if raw_mail_dir else None
        if mail_dir is not None and not dev_mode and not _is_loopback(base_url):
            raise ConfigError(
                f"PULSE_MAIL_DIR is set, but this server answers at "
                f"{base_url}, which other people can reach. Their "
                "confirmation and guardian-consent emails would be written to "
                "a folder on your machine and never arrive.\n\n"
                "Configure SMTP instead, or drop PULSE_MAIL_DIR."
            )

        # Half a Google configuration is worse than none: the button appears
        # and then fails at the last step, after the student has already
        # handed their password to Google.
        has_id = bool(env.get("PULSE_GOOGLE_CLIENT_ID", "").strip())
        has_secret = bool(env.get("PULSE_GOOGLE_CLIENT_SECRET", "").strip())
        if has_id != has_secret:
            missing = (
                "PULSE_GOOGLE_CLIENT_SECRET" if has_id else "PULSE_GOOGLE_CLIENT_ID"
            )
            raise ConfigError(
                f"Google sign-in is half configured: {missing} is not set. Set "
                "both or neither - with only one, the button appears and then "
                "fails after the student has already signed in to Google."
            )

        min_age = _integer("PULSE_MIN_AGE", DEFAULT_MIN_AGE)
        consent_age = _integer("PULSE_CONSENT_AGE", DEFAULT_CONSENT_AGE)
        if min_age < DEFAULT_MIN_AGE:
            raise ConfigError(
                f"PULSE_MIN_AGE is {min_age}. Collecting personal information "
                f"from children under {DEFAULT_MIN_AGE} requires verifiable "
                "parental consent that this server does not implement."
            )
        if consent_age < min_age:
            raise ConfigError(
                f"PULSE_CONSENT_AGE ({consent_age}) is below PULSE_MIN_AGE "
                f"({min_age}), which would leave nobody needing consent."
            )

        allow_ephemeral = _flag("PULSE_ALLOW_EPHEMERAL")
        data_root = env.get("PULSE_SERVER_DATA", "").strip()

        if not dev_mode and not data_root and not allow_ephemeral:
            raise ConfigError(
                "PULSE_SERVER_DATA is not set, so the database would be "
                "written beside the code. On every host that deploys from a "
                "container that directory is replaced on each deploy, and "
                "every account on this server would disappear with it - "
                "silently, and only noticed when students cannot sign in.\n\n"
                "Point it at a mounted volume that survives a redeploy:\n"
                "    PULSE_SERVER_DATA=/data\n\n"
                "If you genuinely mean this to be throwaway - a demo you are "
                "happy to lose - set PULSE_ALLOW_EPHEMERAL=1 as well."
            )

        default_db = Path(data_root or ".") / "pulse-server.db"

        database_path = Path(env.get("PULSE_DATABASE", str(default_db)))
        if not dev_mode and not allow_ephemeral:
            written_to = database_path.as_posix()
            if any(
                written_to == hint or written_to.startswith(hint + "/")
                for hint in EPHEMERAL_HINTS
            ):
                raise ConfigError(
                    f"The database would be written to {written_to}, which is "
                    "inside a directory that container hosts replace on every "
                    "deploy. Every account on this server would disappear "
                    "with it.\n\n"
                    "Mount a volume and point PULSE_SERVER_DATA at it, or set "
                    "PULSE_ALLOW_EPHEMERAL=1 if losing the data is genuinely "
                    "fine."
                )

        return Settings(
            secret_key=secret,
            database_path=database_path,
            base_url=base_url,
            dev_mode=dev_mode,
            access_token_minutes=_integer("PULSE_ACCESS_MINUTES", 15),
            refresh_token_days=_integer("PULSE_REFRESH_DAYS", 30),
            min_age=min_age,
            consent_age=consent_age,
            registration_open=_flag("PULSE_REGISTRATION_OPEN", True),
            accept_telemetry=_flag("PULSE_ACCEPT_TELEMETRY", True),
            serve_web_app=_flag("PULSE_WEB_APP", True),
            smtp_host=env.get("PULSE_SMTP_HOST") or None,
            smtp_port=_integer("PULSE_SMTP_PORT", 587),
            smtp_user=env.get("PULSE_SMTP_USER") or None,
            smtp_password=env.get("PULSE_SMTP_PASSWORD") or None,
            smtp_sender=env.get("PULSE_SMTP_SENDER") or None,
            smtp_use_tls=_flag("PULSE_SMTP_TLS", True),
            mail_dir=mail_dir,
            google_client_id=env.get("PULSE_GOOGLE_CLIENT_ID") or None,
            google_client_secret=env.get("PULSE_GOOGLE_CLIENT_SECRET") or None,
            # Hosts hand the port to the process; almost all of them use PORT,
            # and almost all require binding 0.0.0.0 rather than loopback.
            host=env.get("PULSE_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=_integer("PORT", _integer("PULSE_PORT", 8000)),
            behind_proxy=_flag("PULSE_BEHIND_PROXY"),
            allow_ephemeral_storage=allow_ephemeral,
        )
    finally:
        if environ is not None:
            os.environ.clear()
            os.environ.update(previous)


def generate_secret() -> str:
    """A signing key suitable for PULSE_SECRET_KEY."""
    return secrets.token_urlsafe(48)
