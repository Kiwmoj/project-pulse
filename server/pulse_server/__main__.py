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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pulse_server", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--behind-proxy", action="store_true",
                        help="Trust X-Forwarded-For (only when a proxy sets it).")
    parser.add_argument("--check", action="store_true",
                        help="Validate the configuration and exit.")
    parser.add_argument("--secret", action="store_true",
                        help="Print a signing key and exit.")
    parser.add_argument("--digest", action="store_true",
                        help="Print recent reports and feedback, then exit.")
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

    if args.digest:
        from pulse_server.storage import Store
        from pulse_server.telemetry import Telemetry

        store = Store(settings.database_path)
        store.create_schema()
        print(json.dumps(Telemetry(store).digest(days=args.days), indent=2))
        store.close()
        return 0

    from pulse_server.app import create_app

    app = create_app(settings)
    app.state.behind_proxy = args.behind_proxy

    print(f"PULSE account server")
    print(f"  database   : {settings.database_path}")
    print(f"  base url   : {settings.base_url}")
    print(f"  dev mode   : {settings.dev_mode}")
    print(f"  email      : {'SMTP' if settings.can_send_email else 'written to the log'}")
    print(f"  ages       : {settings.min_age}+ to register, "
          f"guardian approval under {settings.consent_age}")
    if args.check:
        print("\nConfiguration is usable.")
        return 0

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="info",
                proxy_headers=args.behind_proxy,
                forwarded_allow_ips="*" if args.behind_proxy else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
