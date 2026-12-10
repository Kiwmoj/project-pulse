"""Centralised application logging.

A single rotating log file lives next to the database so a user can always find
it, plus an optional console handler for development. ``install_excepthook``
makes sure an unexpected exception is recorded before the process dies.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path
from types import TracebackType
from typing import Callable

from pulse.config.constants import APP_NAME, LOG_BACKUP_COUNT, LOG_MAX_BYTES

_CONSOLE_FORMAT = "%(levelname)-8s %(name)-28s %(message)s"
_FILE_FORMAT = "%(asctime)s %(levelname)-8s %(name)-28s %(message)s"
_ROOT_LOGGER_NAME = "pulse"

_configured = False


def get_logger(name: str) -> logging.Logger:
    """Return a logger inside the application's logger namespace."""
    if name == _ROOT_LOGGER_NAME or name.startswith(f"{_ROOT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")


def configure_logging(
    log_file: Path | None = None,
    *,
    level: str | int = "INFO",
    to_console: bool = True,
    force: bool = False,
) -> logging.Logger:
    """Configure the ``pulse`` logger tree.

    Calling this more than once is a no-op unless ``force`` is set, which keeps
    tests and repeated start-ups from stacking duplicate handlers.
    """
    global _configured
    logger = logging.getLogger(_ROOT_LOGGER_NAME)

    if _configured and not force:
        return logger

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    logger.setLevel(level)
    logger.propagate = False

    if to_console:
        console = logging.StreamHandler(stream=sys.stderr)
        console.setFormatter(logging.Formatter(_CONSOLE_FORMAT))
        logger.addHandler(console)

    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setFormatter(logging.Formatter(_FILE_FORMAT))
            logger.addHandler(file_handler)
        except OSError as exc:  # pragma: no cover - depends on filesystem
            logger.warning("File logging disabled, cannot write %s: %s", log_file, exc)

    if not logger.handlers:
        logger.addHandler(logging.NullHandler())

    _configured = True
    logger.debug("%s logging configured at level %s", APP_NAME, level)
    return logger


def install_excepthook(on_error: Callable[[BaseException], None] | None = None) -> None:
    """Route uncaught exceptions through the log file before the app exits."""
    logger = logging.getLogger(_ROOT_LOGGER_NAME)
    previous = sys.excepthook

    def _hook(
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            previous(exc_type, exc, tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        if on_error is not None:
            try:
                on_error(exc)
            except Exception:  # pragma: no cover - last-resort guard
                logger.exception("Error handler itself failed")

    sys.excepthook = _hook
