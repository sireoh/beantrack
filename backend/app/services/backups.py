"""BeanTrack-specific settings and error adapter for the reusable backup manager."""

import sqlite3
from pathlib import Path
from typing import Literal
from contextlib import closing

from b2_backup import (
    BACKUP_SUFFIX,
    DAILY_BACKUP_PREFIX,
    MANUAL_BACKUP_PREFIX,
    BackupFileNotFoundError,
    B2File,
    InvalidBackupError,
    SQLiteBackupManager,
)
from app.clients.b2 import B2Client
from app.core.errors import ConflictError, InvalidRequestError, NotFoundError

BACKUP_PREFIX = MANUAL_BACKUP_PREFIX
DAILY_LABEL = "daily"
MANUAL_LABEL = "manual"
CONTENT_TYPE = "application/gzip"

BackupKind = Literal["manual", "daily"]


def create_backup(
    b2: B2Client,
    db_path: Path,
    *,
    kind: BackupKind = "manual",
    pre_restore: bool = False,
) -> B2File:
    return _manager(b2, db_path).create_backup(kind=kind, pre_restore=pre_restore)


def list_backups(b2: B2Client) -> list[B2File]:
    return _manager(b2).list_backups()


def prune_daily_backups(b2: B2Client, keep: int) -> list[B2File]:
    return _manager(b2).prune_daily_backups(keep)


def delete_backup(b2: B2Client, file_id: str) -> B2File:
    try:
        return _manager(b2).delete_backup(file_id)
    except BackupFileNotFoundError as exc:
        raise NotFoundError(str(exc)) from exc


def restore_backup(b2: B2Client, db_path: Path, name: str) -> tuple[B2File, B2File]:
    try:
        return _manager(b2, db_path).restore_backup(
            name,
            validate_snapshot=lambda snapshot: _check_schema_version(snapshot, db_path),
        )
    except BackupFileNotFoundError as exc:
        raise InvalidRequestError(str(exc)) from exc
    except InvalidBackupError as exc:
        raise InvalidRequestError(str(exc)) from exc


def backup_kind(file: B2File) -> BackupKind:
    """Classify a file by its generated suffix, with legacy files treated as manual."""
    return "daily" if file.name.endswith(f"-{DAILY_LABEL}{BACKUP_SUFFIX}") else "manual"


def _manager(b2: B2Client, db_path: Path | None = None) -> SQLiteBackupManager:
    return SQLiteBackupManager(b2, db_path, name_prefix="beantrack")


def _check_schema_version(snapshot: sqlite3.Connection, db_path: Path) -> None:
    with closing(sqlite3.connect(db_path)) as live:
        live_version = _schema_version(live)
    snapshot_version = _schema_version(snapshot)
    if snapshot_version != live_version:
        raise ConflictError(
            f"Backup uses database schema {snapshot_version or 'unknown'}, but the app is on "
            f"{live_version or 'unknown'}. Restore it with a matching app version."
        )


def _schema_version(conn: sqlite3.Connection) -> str | None:
    try:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.OperationalError:
        return None
    return str(row[0]) if row else None
