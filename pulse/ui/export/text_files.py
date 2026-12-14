"""Writing a text file without losing what was already there by accident."""

from __future__ import annotations

from pathlib import Path

from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger

logger = get_logger(__name__)


def write_text(path: Path | str, text: str) -> Path:
    """Write ``text`` to ``path`` as UTF-8, and say where it went.

    The write goes to a temporary file beside the target first, so a failure
    half way through cannot leave the student with a truncated export in
    place of a file they already had.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(target)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        logger.error("Could not write %s: %s", target, error)
        raise PulseError(f"Could not write {target.name}: {error}") from error
    logger.info("Wrote %s (%d characters)", target, len(text))
    return target
