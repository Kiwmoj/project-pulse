"""Backup, restore and export: the student's own copy of their own records.

Three rules decide everything in this file.

Nothing is written anywhere the student did not choose. A backup is a plain
JSON file they can read, keep, move to a memory stick or delete; it never
leaves the machine.

Nothing is replaced without a copy of what was there. A restore writes a
safety backup of the current database first and says where it went, so the
word "restore" can never mean "lose what I had".

Nothing is dropped in silence. A file that is not a Pulse backup is refused
with the reason. A backup from a newer build is refused rather than half
read. A table or column the file holds that this build does not is reported
by name in the result, never quietly skipped.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from pulse.core.errors import PulseError
from pulse.core.logging_setup import get_logger
from pulse.data.context import DataContext
from pulse.data.migrations import TARGET_SCHEMA_VERSION

logger = get_logger(__name__)

#: Written into every backup so a file can identify itself.
FORMAT_NAME: Final[str] = "pulse-backup"
FORMAT_VERSION: Final[int] = 1
#: Tables that hold nothing worth restoring.
SKIPPED_TABLES: Final[frozenset[str]] = frozenset({"schema_migrations"})
#: Who the student is and how they set Pulse up, as opposed to what they
#: recorded. Deleting the records leaves these alone; deleting everything
#: takes them too, which returns Pulse to the state of a first start.
IDENTITY_TABLES: Final[frozenset[str]] = frozenset({"user_profiles", "user_settings"})
#: What "Delete" can be asked to remove.
ERASE_SCOPES: Final[tuple[str, ...]] = ("records", "everything")


@dataclass(frozen=True, slots=True)
class BackupSummary:
    """What a backup holds, after it was written or read."""

    path: Path
    created_at: str
    schema_version: int
    counts: dict[str, int] = field(default_factory=dict)
    size_bytes: int = 0

    @property
    def total_records(self) -> int:
        return sum(self.counts.values())

    @property
    def summary(self) -> str:
        tables = len([name for name, count in self.counts.items() if count])
        records = self.total_records
        return (
            f"{records} record{'' if records == 1 else 's'} "
            f"across {tables} table{'' if tables == 1 else 's'}"
        )


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """What restoring a file would do, worked out before anything is touched."""

    summary: BackupSummary
    #: Tables in the file this build has no table for.
    unknown_tables: tuple[str, ...] = ()
    #: (table, column) pairs in the file this build has no column for.
    unknown_columns: tuple[tuple[str, str], ...] = ()
    #: Why the file cannot be restored at all. Empty means it can.
    refusal: str = ""

    @property
    def can_restore(self) -> bool:
        return not self.refusal

    @property
    def has_losses(self) -> bool:
        return bool(self.unknown_tables or self.unknown_columns)

    @property
    def loss_note(self) -> str:
        """Said out loud before the student agrees to anything."""
        if not self.has_losses:
            return ""
        parts = []
        if self.unknown_tables:
            parts.append(
                "tables this build does not have: "
                + ", ".join(sorted(self.unknown_tables))
            )
        if self.unknown_columns:
            parts.append(
                "columns this build does not have: "
                + ", ".join(
                    f"{table}.{column}"
                    for table, column in sorted(self.unknown_columns)
                )
            )
        return (
            "This file holds "
            + "; and ".join(parts)
            + ". Those would not be restored."
        )


@dataclass(frozen=True, slots=True)
class ErasePlan:
    """What a deletion would remove, worked out before anything is removed."""

    scope: str
    counts: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def tables(self) -> tuple[str, ...]:
        return tuple(sorted(name for name, count in self.counts.items() if count))


@dataclass(frozen=True, slots=True)
class EraseResult:
    """What a deletion actually removed, and where the copy of it went."""

    scope: str
    deleted: dict[str, int]
    safety_copy: Path

    @property
    def total(self) -> int:
        return sum(self.deleted.values())


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """What a restore actually did."""

    restored: dict[str, int]
    safety_copy: Path
    skipped_tables: tuple[str, ...] = ()
    skipped_columns: tuple[tuple[str, str], ...] = ()

    @property
    def total_records(self) -> int:
        return sum(self.restored.values())

    @property
    def summary(self) -> str:
        records = self.total_records
        return (
            f"{records} record{'' if records == 1 else 's'} restored. "
            f"Your previous database was copied to {self.safety_copy.name} first."
        )


class BackupService:
    """Writes backups, reads them back, and exports plain CSV."""

    def __init__(self, data: DataContext) -> None:
        self._data = data

    # ---------------------------------------------------------------- backup

    def table_counts(self) -> dict[str, int]:
        """How many records each table holds right now."""
        return {
            name: self._data.db.row_count(name)
            for name in sorted(self._data.db.table_names())
            if name not in SKIPPED_TABLES
        }

    def write_backup(self, path: Path | str) -> BackupSummary:
        """Write every record to ``path`` as JSON."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)

        tables: dict[str, list[dict[str, Any]]] = {}
        for name in sorted(self._data.db.table_names()):
            if name in SKIPPED_TABLES:
                continue
            rows = self._data.db.query_all(f"SELECT * FROM {name}")  # noqa: S608
            tables[name] = [dict(row) for row in rows]

        payload = {
            "format": FORMAT_NAME,
            "format_version": FORMAT_VERSION,
            "schema_version": self._data.db.schema_version,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "application": "Pulse",
            "tables": tables,
        }
        temporary = target.with_name(target.name + ".part")
        try:
            temporary.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
            temporary.replace(target)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            logger.error("Could not write the backup %s: %s", target, error)
            raise PulseError(f"Could not write {target.name}: {error}") from error

        summary = BackupSummary(
            path=target,
            created_at=str(payload["created_at"]),
            schema_version=int(payload["schema_version"]),
            counts={name: len(rows) for name, rows in tables.items()},
            size_bytes=target.stat().st_size,
        )
        logger.info("Wrote backup %s: %s", target, summary.summary)
        return summary

    # --------------------------------------------------------------- reading

    def read_plan(self, path: Path | str) -> RestorePlan:
        """Read a backup and work out what restoring it would do.

        Nothing is written by this: it is what the confirmation is built from.
        """
        source = Path(path)
        payload = self._load(source)

        refusal = ""
        schema_version = int(payload.get("schema_version") or 0)
        if schema_version > TARGET_SCHEMA_VERSION:
            refusal = (
                f"This backup was written by a newer version of Pulse "
                f"(database format {schema_version}; this build understands "
                f"{TARGET_SCHEMA_VERSION}). Update Pulse and try again."
            )

        tables = payload.get("tables")
        if not isinstance(tables, dict):
            raise PulseError(f"{source.name} does not hold any Pulse records.")

        counts: dict[str, int] = {}
        unknown_tables: list[str] = []
        unknown_columns: list[tuple[str, str]] = []
        for name, rows in tables.items():
            if not isinstance(rows, list):
                raise PulseError(f"The '{name}' records in {source.name} are unreadable.")
            counts[name] = len(rows)
            if name in SKIPPED_TABLES:
                continue
            if not self._data.db.table_exists(name):
                unknown_tables.append(name)
                continue
            known = set(self._data.db.column_names(name))
            for row in rows:
                if not isinstance(row, dict):
                    raise PulseError(
                        f"A '{name}' record in {source.name} is not a record."
                    )
                for column in row:
                    if column not in known and (name, column) not in unknown_columns:
                        unknown_columns.append((name, column))

        summary = BackupSummary(
            path=source,
            created_at=str(payload.get("created_at") or "unknown"),
            schema_version=schema_version,
            counts=counts,
            size_bytes=source.stat().st_size,
        )
        return RestorePlan(
            summary=summary,
            unknown_tables=tuple(unknown_tables),
            unknown_columns=tuple(unknown_columns),
            refusal=refusal,
        )

    def _load(self, source: Path) -> dict[str, Any]:
        if not source.exists():
            raise PulseError(f"There is no file at {source}.")
        try:
            text = source.read_text(encoding="utf-8")
        except OSError as error:
            raise PulseError(f"Could not read {source.name}: {error}") from error
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as error:
            raise PulseError(
                f"{source.name} is not a Pulse backup: it is not readable JSON."
            ) from error
        if not isinstance(payload, dict) or payload.get("format") != FORMAT_NAME:
            raise PulseError(f"{source.name} is not a Pulse backup file.")
        return payload

    # -------------------------------------------------------------- restoring

    def restore(self, path: Path | str, *, plan: RestorePlan | None = None) -> RestoreResult:
        """Replace the stored records with the ones in ``path``.

        A copy of the current database is written first, and the whole
        restore runs in one transaction: if any part of it fails, the
        database is left exactly as it was.
        """
        source = Path(path)
        plan = plan or self.read_plan(source)
        if not plan.can_restore:
            raise PulseError(plan.refusal)

        safety = self.write_safety_copy()
        payload = self._load(source)
        tables: dict[str, list[dict[str, Any]]] = payload["tables"]

        restored: dict[str, int] = {}
        db = self._data.db
        with db.transaction() as connection:
            connection.execute("PRAGMA defer_foreign_keys = ON")
            for name in reversed(sorted(tables)):
                if name in SKIPPED_TABLES or not db.table_exists(name):
                    continue
                connection.execute(f"DELETE FROM {name}")  # noqa: S608
            for name, rows in sorted(tables.items()):
                if name in SKIPPED_TABLES or not db.table_exists(name):
                    continue
                known = set(db.column_names(name))
                written = 0
                for row in rows:
                    columns = [column for column in row if column in known]
                    if not columns:
                        continue
                    marks = ", ".join("?" for _ in columns)
                    names = ", ".join(columns)
                    connection.execute(
                        f"INSERT INTO {name} ({names}) VALUES ({marks})",  # noqa: S608
                        tuple(row[column] for column in columns),
                    )
                    written += 1
                restored[name] = written

        logger.info(
            "Restored %s records from %s (safety copy at %s)",
            sum(restored.values()),
            source,
            safety,
        )
        return RestoreResult(
            restored=restored,
            safety_copy=safety,
            skipped_tables=plan.unknown_tables,
            skipped_columns=plan.unknown_columns,
        )

    def write_safety_copy(
        self, folder: Path | None = None, *, prefix: str = "pulse-before-restore"
    ) -> Path:
        """Copy the current records somewhere safe before anything replaces them."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        database_path = self._data.db.path
        if folder is None:
            if self._data.db.is_memory:
                # A database held in memory has no folder of its own, and
                # guessing one would scatter copies of somebody's records
                # through their documents. The caller must say where.
                raise PulseError(
                    "Pulse needs a folder to write the copy into.",
                    detail="this database is held in memory and has no folder",
                )
            folder = Path(database_path).parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{prefix}-{stamp}.json"
        self.write_backup(target)
        return target

    # ---------------------------------------------------------------- erasing

    def erase_tables(self, scope: str) -> tuple[str, ...]:
        """The tables a deletion of this scope would empty."""
        if scope not in ERASE_SCOPES:
            raise PulseError(f"Pulse does not know how to delete '{scope}'.")
        names = [
            name
            for name in sorted(self._data.db.table_names())
            if name not in SKIPPED_TABLES
        ]
        if scope == "records":
            return tuple(name for name in names if name not in IDENTITY_TABLES)
        return tuple(names)

    def erase_plan(self, scope: str = "records") -> ErasePlan:
        """Count what deleting would remove. Nothing is written."""
        counts = {
            name: self._data.db.row_count(name) for name in self.erase_tables(scope)
        }
        return ErasePlan(scope=scope, counts=counts)

    def erase(self, scope: str = "records", *, folder: Path | None = None) -> EraseResult:
        """Delete the stored records, after copying them to a file first.

        A student is entitled to remove what they have recorded, and that is
        the whole point of this; but "delete everything" typed in a moment of
        frustration should not be the end of four years of training. A full
        backup is written first and its path is returned, so the deletion is
        always one restore away from being undone, and the deletion itself is
        one transaction: it happens completely or not at all.
        """
        plan = self.erase_plan(scope)
        safety = self.write_safety_copy(folder, prefix="pulse-before-delete")

        with self._data.db.transaction():
            # The tables point at each other, and emptying them one by one in
            # alphabetical order would break those references half-way
            # through; deferring the check to the end of the transaction lets
            # the whole deletion stand or fall together.
            self._data.db.execute("PRAGMA defer_foreign_keys = ON")
            for name in plan.tables:
                self._data.db.execute(f"DELETE FROM {name}")  # noqa: S608
        # What was counted before the deletion, not what each statement
        # reported: removing an activity already takes the sets and the
        # experience recorded against it, so the later statements find
        # nothing left to delete and would under-report what went.
        deleted = {name: count for name, count in plan.counts.items() if count}
        logger.info(
            "Deleted %s records from %s tables (%s)",
            sum(deleted.values()),
            len(deleted),
            scope,
        )
        return EraseResult(scope=scope, deleted=deleted, safety_copy=safety)

    # ----------------------------------------------------------------- export

    def table_csv(self, table: str) -> str:
        """One table as CSV, exactly as it is stored."""
        if not self._data.db.table_exists(table):
            raise PulseError(f"There is no '{table}' table in this database.")
        columns = self._data.db.column_names(table)
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(columns)
        for row in self._data.db.query_all(f"SELECT * FROM {table}"):  # noqa: S608
            writer.writerow([row[column] for column in columns])
        return buffer.getvalue()
