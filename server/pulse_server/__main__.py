"""Run the server.

    python -m pulse_server              # serve
    python -m pulse_server --check      # validate the configuration and exit
    python -m pulse_server --secret     # print a usable PULSE_SECRET_KEY
    python -m pulse_server --digest     # print what has come in lately
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from pulse_server.config import ConfigError, generate_secret, load_settings


def _storage_problem(settings) -> str | None:
    """Whether the database directory exists and can be written to.

    Checked without creating the database, because the useful moment to ask is
    in a deploy script, before anything has started serving.
    """
    folder = settings.database_path.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return f"{folder}: {error}"
    probe = folder / ".pulse-write-test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as error:
        return f"{folder} is not writable: {error}"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pulse_server", description=__doc__)
    # Defaults come from the environment, because that is how every host
    # tells a process where to listen: PORT is injected, and binding loopback
    # inside a container makes the service unreachable with no error anywhere.
    parser.add_argument("--host", default=None,
                        help="Default: PULSE_HOST, else 127.0.0.1.")
    parser.add_argument("--port", type=int, default=None,
                        help="Default: PORT, else PULSE_PORT, else 8000.")
    parser.add_argument("--behind-proxy", action="store_true", default=None,
                        help="Trust X-Forwarded-For (only when a proxy sets it).")
    parser.add_argument("--check", action="store_true",
                        help="Validate the configuration and exit.")
    parser.add_argument("--secret", action="store_true",
                        help="Print a signing key and exit.")
    parser.add_argument("--digest", action="store_true",
                        help="Print recent reports and feedback, then exit.")
    parser.add_argument("--test-email", metavar="ADDRESS", default=None,
                        help="Send one test message there and exit.")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)-8s %(name)-28s %(message)s",
    )

    if args.secret:
        print(generate_secret())
        return 0

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration problem:\n\n{exc}\n", file=sys.stderr)
        return 2

    if args.test_email:
        # Worth doing before anybody creates an account. A server whose email
        # does not work looks completely healthy: it starts, it answers, it
        # accepts a registration - and then the confirmation never arrives and
        # the account can never sync. This is the cheapest way to find out.
        from pulse_server.mail import Message, build_mailer

        try:
            mailer = build_mailer(settings, logging.getLogger("pulse_server"))
        except RuntimeError as exc:
            print(f"Cannot send email:\n\n{exc}\n", file=sys.stderr)
            return 2
        print(f"Sending a test message to {args.test_email} ...")
        try:
            mailer.send(
                Message(
                    to=args.test_email,
                    subject="PULSE test message",
                    body=(
                        "This is a test from your PULSE account server.\n\n"
                        "If you are reading it, the confirmation and "
                        "guardian-consent emails will reach people too.\n\n"
                        f"Server: {settings.base_url}\n"
                    ),
                )
            )
        except Exception as exc:  # noqa: BLE001 - the whole point is the reason
            print(f"\nIt did not send:\n\n  {type(exc).__name__}: {exc}\n",
                  file=sys.stderr)
            if settings.smtp_host and "gmail" in settings.smtp_host:
                print(
                    "With Gmail this is almost always the password. A normal\n"
                    "Google password will not work: you need an App Password,\n"
                    "which needs 2-Step Verification turned on first.\n",
                    file=sys.stderr,
                )
            return 1
        print("Sent. Check the inbox, and the spam folder.")
        return 0

    if args.digest:
        from pulse_server.storage import Store
        from pulse_server.telemetry import Telemetry

        store = Store(settings.database_path)
        store.create_schema()
        print(json.dumps(Telemetry(store).digest(days=args.days), indent=2))
        store.close()
        return 0

    from pulse_server.app import create_app

    host = args.host if args.host is not None else settings.host
    port = args.port if args.port is not None else settings.port
    behind_proxy = (
        args.behind_proxy if args.behind_proxy is not None else settings.behind_proxy
    )

    print("PULSE account server")
    print(f"  listening  : {host}:{port}")
    print(f"  database   : {settings.database_path}")
    print(f"  base url   : {settings.base_url}")
    print(f"  dev mode   : {settings.dev_mode}")
    if settings.smtp_host and settings.smtp_sender:
        how_email_goes = f"SMTP via {settings.smtp_host}"
    elif settings.mail_dir is not None:
        how_email_goes = f"written as files to {settings.mail_dir}"
    else:
        how_email_goes = "written to the log (development only)"
    print(f"  email      : {how_email_goes}")
    print(f"  ages       : {settings.min_age}+ to register, "
          f"guardian approval under {settings.consent_age}")
    if settings.allow_ephemeral_storage and not settings.dev_mode:
        print()
        print("  WARNING: PULSE_ALLOW_EPHEMERAL is set. If this host replaces")
        print("  its filesystem on redeploy, every account here goes with it.")

    if args.check:
        # Deliberately does not build the application: a configuration check
        # that creates the database cannot be run before the volume is
        # mounted, which is exactly when a deploy script wants to run it.
        problem = _storage_problem(settings)
        if problem:
            print(f"\nThe database directory is not usable:\n\n{problem}\n",
                  file=sys.stderr)
            return 2
        print("\nConfiguration is usable, and the database directory is writable.")
        return 0

    app = create_app(settings)
    app.state.behind_proxy = behind_proxy

    import uvicorn

    uvicorn.run(app, host=host, port=port, log_level="info",
                proxy_headers=behind_proxy,
                forwarded_allow_ips="*" if behind_proxy else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
