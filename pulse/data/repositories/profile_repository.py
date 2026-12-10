"""Access to the single local user profile."""

from __future__ import annotations

from pulse.core.logging_setup import get_logger
from pulse.data.models import UserProfile
from pulse.data.repositories.base import BaseRepository

logger = get_logger(__name__)


class UserProfileRepository(BaseRepository):
    """Reads and writes the active profile.

    A Pulse installation belongs to one student, so the repository treats the
    lowest-id row as *the* profile rather than exposing a collection.
    """

    table = "user_profiles"

    def get_active(self) -> UserProfile | None:
        row = self.db.query_one(f"SELECT * FROM {self.table} ORDER BY id LIMIT 1")  # noqa: S608
        return UserProfile.from_row(row) if row is not None else None

    def get_by_id(self, profile_id: int) -> UserProfile | None:
        row = self._row_by_id(profile_id)
        return UserProfile.from_row(row) if row is not None else None

    def save(self, profile: UserProfile) -> UserProfile:
        """Insert or update the profile and return it with its stored id."""
        values = profile.to_row(exclude={"created_at", "updated_at"})
        with self.db.transaction():
            if profile.id is None:
                new_id = self.db.insert(self.table, values)
            else:
                new_id = profile.id
                assignments = ", ".join(f"{column} = :{column}" for column in values)
                self.db.execute(
                    f"UPDATE {self.table} SET {assignments}, "  # noqa: S608
                    "updated_at = datetime('now') WHERE id = :id",
                    {**values, "id": new_id},
                )
        logger.debug("Saved user profile id=%s", new_id)
        stored = self.get_by_id(new_id)
        if stored is None:  # pragma: no cover - would mean the row vanished
            return profile.model_copy(update={"id": new_id})
        return stored

    def set_display_name(self, display_name: str) -> UserProfile:
        """Rename the profile, creating it when this is a fresh install."""
        current = self.get_active()
        if current is None:
            return self.save(UserProfile(display_name=display_name))
        return self.save(current.model_copy(update={"display_name": display_name}))
