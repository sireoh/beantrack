"""Gzip-compressed SQLite backup, retention, and restore operations."""

import gzip
import sqlite3
import tempfile
import uuid
import zlib
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol

from b2_backup.client import B2File

MANUAL_BACKUP_PREFIX = "manual-backups/"
DAILY_BACKUP_PREFIX = "daily-backups/"
BACKUP_SUFFIX = ".db.gz"
CONTENT_TYPE = "application/gzip"
LOCK_TIMEOUT_SECONDS = 30

BackupKind = Literal["manual", "daily"]
SnapshotValidator = Callable[[sqlite3.Connection], None]


class B2Storage(Protocol):
    def upload(self, name: str, data: bytes, content_type: str) -> B2File: ...

    def list_files(self, prefix: str) -> list[B2File]: ...

    def delete(self, file: B2File) -> None: ...

    def download(self, name: str) -> bytes: ...


class BackupError(Exception):
    """Base error for local backup operations."""


class BackupFileNotFoundError(BackupError):
    """The named backup is not present in the configured backup folders."""


class InvalidBackupError(BackupError):
    """The backup name or backup data is invalid."""


class SQLiteBackupManager:
    """Create, list, prune, delete, and restore SQLite backups in B2.

    Args:
        b2: An authenticated or not-yet-authenticated B2 client.
        database_path: Path to the live SQLite database.
        name_prefix: Prefix included in generated backup filenames.
        manual_prefix: B2 folder for manual and pre-restore snapshots.
        daily_prefix: B2 folder for scheduled snapshots.
        suffix: Filename suffix used to recognize backup files.
    """

    def __init__(
        self,
        b2: B2Storage,
        database_path: Path | None = None,
        *,
        name_prefix: str = "database",
        manual_prefix: str = MANUAL_BACKUP_PREFIX,
        daily_prefix: str = DAILY_BACKUP_PREFIX,
        suffix: str = BACKUP_SUFFIX,
    ) -> None:
        self._b2 = b2
        self._database_path = Path(database_path) if database_path is not None else None
        self._name_prefix = name_prefix
        self._manual_prefix = manual_prefix
        self._daily_prefix = daily_prefix
        self._suffix = suffix

    def create_backup(
        self, *, kind: BackupKind = "manual", pre_restore: bool = False
    ) -> B2File:
        """Take a consistent SQLite snapshot, gzip it, and upload it to B2."""
        self._require_database_path()
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        prefix = self._daily_prefix if kind == "daily" else self._manual_prefix
        label = "-pre-restore-manual" if pre_restore else f"-{kind}"
        name = f"{prefix}{self._name_prefix}-{timestamp}-{uuid.uuid4().hex[:8]}{label}{self._suffix}"
        data = gzip.compress(self._snapshot())
        return self._b2.upload(name, data, CONTENT_TYPE)

    def list_backups(self) -> list[B2File]:
        """List manual and daily backups, newest first."""
        files = [
            file
            for prefix in (self._manual_prefix, self._daily_prefix)
            for file in self._b2.list_files(prefix)
            if file.name.endswith(self._suffix)
        ]
        return sorted(files, key=lambda file: file.uploaded_at, reverse=True)

    def prune_daily_backups(self, keep: int) -> list[B2File]:
        """Delete older scheduled snapshots while never pruning manual backups."""
        daily = sorted(
            (
                file
                for file in self._b2.list_files(self._daily_prefix)
                if file.name.endswith(f"-daily{self._suffix}")
            ),
            key=lambda file: file.uploaded_at,
            reverse=True,
        )
        stale = daily[max(keep, 0) :]
        for file in stale:
            self._b2.delete(file)
        return stale

    def delete_backup(self, file_id: str) -> B2File:
        """Delete a listed backup by B2 file ID; other bucket files are untouched."""
        backup = next((file for file in self.list_backups() if file.id == file_id), None)
        if backup is None:
            raise BackupFileNotFoundError("Backup not found")
        self._b2.delete(backup)
        return backup

    def restore_backup(
        self,
        name: str,
        *,
        validate_snapshot: SnapshotValidator | None = None,
    ) -> tuple[B2File, B2File]:
        """Restore a backup after first uploading a safety snapshot.

        ``validate_snapshot`` can enforce application-specific compatibility rules before the
        live database is changed. It receives a read-only-intended connection to the snapshot.
        """
        valid_prefix = name.startswith((self._manual_prefix, self._daily_prefix))
        valid_daily = name.startswith(self._daily_prefix) and name.endswith(
            f"-daily{self._suffix}"
        )
        if (
            not valid_prefix
            or not name.endswith(self._suffix)
            or ".." in name
            or (name.startswith(self._daily_prefix) and not valid_daily)
        ):
            raise InvalidBackupError("Not a recognized backup name")
        database_path = self._require_database_path()

        restored = next((file for file in self.list_backups() if file.name == name), None)
        if restored is None:
            raise BackupFileNotFoundError(f"Backup {name} does not exist")

        try:
            data = gzip.decompress(self._b2.download(name))
        except (OSError, EOFError, zlib.error) as exc:
            raise InvalidBackupError("Backup file is not a valid gzip archive") from exc

        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "restore.db"
            snapshot_path.write_bytes(data)
            with closing(sqlite3.connect(snapshot_path)) as snapshot:
                self._validate_sqlite(snapshot)
                if validate_snapshot is not None:
                    validate_snapshot(snapshot)
                safety = self.create_backup(pre_restore=True)
                with closing(
                    sqlite3.connect(database_path, timeout=LOCK_TIMEOUT_SECONDS)
                ) as live:
                    snapshot.backup(live)
        return restored, safety

    def _snapshot(self) -> bytes:
        database_path = self._require_database_path()
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "snapshot.db"
            with closing(
                sqlite3.connect(database_path, timeout=LOCK_TIMEOUT_SECONDS)
            ) as connection:
                connection.execute("VACUUM INTO ?", (str(output),))
            return output.read_bytes()

    def _require_database_path(self) -> Path:
        if self._database_path is None:
            raise BackupError("A database path is required for snapshot and restore operations")
        return self._database_path

    @staticmethod
    def _validate_sqlite(snapshot: sqlite3.Connection) -> None:
        try:
            result = snapshot.execute("PRAGMA quick_check").fetchone()
        except sqlite3.DatabaseError as exc:
            raise InvalidBackupError("Backup is not a SQLite database") from exc
        if not result or result[0] != "ok":
            raise InvalidBackupError("Backup failed SQLite's integrity check")
