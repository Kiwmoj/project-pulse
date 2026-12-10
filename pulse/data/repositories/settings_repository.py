"""Key/value preference storage.

Values are JSON-encoded so booleans, numbers, strings and small lists all round
trip with their type intact, and the stored text stays readable if someone
inspects the database with an external tool.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from pulse.core.logging_setup import get_logger
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)

_MISSING = object()


class SettingsRepository(BaseRepository):
    """Durable storage for user preferences."""

    table = "user_settings"

    # ------------------------------------------------------------------ reads

    def get(self, key: str, default: Any = None) -> Any:
        row = self.db.query_one(f"SELECT value FROM {self.table} WHERE key = ?", (key,))  # noqa: S608
        if row is None:
            return default
        return _decode(row["value"], default)

    def get_str(self, key: str, default: str = "") -> str:
        value = self.get(key, _MISSING)
        return value if isinstance(value, str) else default

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.get(key, _MISSING)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return default

    def get_int(self, key: str, default: int = 0) -> int:
        value = self.get(key, _MISSING)
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                return default
        return default

    def get_all(self) -> dict[str, Any]:
        rows = self.db.query_all(f"SELECT key, value FROM {self.table} ORDER BY key")  # noqa: S608
        return {str(row["key"]): _decode(row["value"], None) for row in rows}

    def has(self, key: str) -> bool:
        return self.db.query_one(f"SELECT 1 FROM {self.table} WHERE key = ?", (key,)) is not None  # noqa: S608

    # ----------------------------------------------------------------- writes

    def set(self, key: str, value: Any) -> None:
        """Write one preference, replacing any previous value."""
        with self.db.transaction():
            self._upsert(key, value)
        logger.debug("Setting saved: %s", key)

    def set_many(self, values: Mapping[str, Any]) -> None:
        """Write several preferences atomically - all of them, or none."""
        if not values:
            return
        with self.db.transaction():
            for key, value in values.items():
                self._upsert(key, value)
        logger.debug("Settings saved: %s", ", ".join(sorted(values)))

    def remove(self, key: str) -> bool:
        with self.db.transaction():
            cursor = self.db.execute(f"DELETE FROM {self.table} WHERE key = ?", (key,))  # noqa: S608
        return cursor.rowcount > 0

    def _upsert(self, key: str, value: Any) -> None:
        self.db.execute(
            f"INSERT INTO {self.table} (key, value, updated_at) "  # noqa: S608
            "VALUES (:key, :value, datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value = :value, updated_at = datetime('now')",
            {"key": key, "value": json.dumps(value)},
        )


def _decode(raw: Any, default: Any) -> Any:
    """Decode a stored value, tolerating rows written as plain text."""
    if not isinstance(raw, str):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw if raw else (None if default is _MISSING else default)
