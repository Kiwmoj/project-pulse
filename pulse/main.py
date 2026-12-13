"""Command-line entry point.

Normal use is ``python -m pulse``. The flags exist for development and for
verifying an installation without opening a window.
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from pulse.config.app_config import load_config
from pulse.config.constants import APP_DISPLAY_NAME, APP_VERSION


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse",
        description=f"{APP_DISPLAY_NAME} - fitness, movement and productivity for students.",
    )
    parser.add_argument(
        "--data-dir",
        metavar="PATH",
        help="Store the database and logs here instead of the default location.",
    )
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        help="Console and file log level (default INFO).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Open and migrate the database, report its state, then exit without a window.",
    )
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help=(
            "Development only: fill the database with sample records so the dashboard "
            "can be inspected with data, then exit."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{APP_DISPLAY_NAME} {APP_VERSION}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = load_config(data_dir=args.data_dir, log_level=args.log_level)

    if args.check:
        return _run_check(config)
    if args.seed_demo:
        return _run_seed(config)

    from pulse.app import PulseApplication

    return PulseApplication(config).run()


def _run_check(config: object) -> int:
    """Headless verification: open the database, print its state, exit."""
    from pulse.config.app_config import AppConfig
    from pulse.core.errors import PulseError
    from pulse.core.logging_setup import configure_logging
    from pulse.data.context import DataContext

    assert isinstance(config, AppConfig)
    config.ensure_dirs()
    configure_logging(config.log_path, level=config.log_level, force=True)
    try:
        with DataContext.from_config(config) as data:
            info = data.describe()
            print(f"{APP_DISPLAY_NAME} {APP_VERSION}")
            print(f"  database       : {info.path}")
            print(f"  schema version : {info.schema_version} (target {info.target_schema_version})")
            print(f"  migrations     : {info.migrations_applied}")
            print(f"  tables         : {info.table_count}")
            print(f"  records        : {info.total_records}")
            print(f"  integrity      : {'ok' if data.db.integrity_check() else 'FAILED'}")
            print(f"  log file       : {config.log_path}")
    except PulseError as exc:
        print(f"Check failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _run_seed(config: object) -> int:
    from pulse.config.app_config import AppConfig
    from pulse.core.errors import PulseError
    from pulse.core.logging_setup import configure_logging
    from pulse.data.context import DataContext
    from pulse.data.demo_data import seed_demo_data
    from pulse.services.achievement_service import AchievementService
    from pulse.services.quest_service import QuestService
    from pulse.services.xp_service import XPService
    from pulse.core.datetime_utils import today

    assert isinstance(config, AppConfig)
    config.ensure_dirs()
    configure_logging(config.log_path, level=config.log_level, force=True)
    try:
        with DataContext.from_config(config) as data:
            summary = seed_demo_data(data)
            # Experience and achievements are worked out from the records
            # rather than written alongside them, so they are brought up to
            # date here the same way the application does it on start-up.
            xp = XPService(data)
            summary["xp_events"] = xp.sync().awarded
            review = AchievementService(data, xp).review(today=today())
            summary["achievements"] = len(review.unlocked)
            summary["quests_offered"] = len(QuestService(data, xp).suggest())
    except PulseError as exc:
        print(f"Seeding failed: {exc}", file=sys.stderr)
        return 1
    print("Sample development data written:")
    for name, count in summary.items():
        print(f"  {name:<16}: {count}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
