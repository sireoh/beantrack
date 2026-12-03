"""Manual database snapshots to Backblaze B2, and restoring from them.

Used by the admin API and the daily backup; needs nothing installed, so it works anywhere,
including Windows. Snapshots are gzip-compressed SQLite files under separate manual and daily B2 prefixes.

- Backup uses `VACUUM INTO`, which writes a consistent copy while the app keeps running.
- Restore uses SQLite's online backup API to copy the snapshot *into* the live database,
  so open connections see the change through normal locking.
  A safety snapshot of the current database is uploaded first.
"""

import gzip
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Literal

from app.clients.b2 import B2Client, B2File
from app.core.errors import ConflictError, InvalidRequestError, NotFoundError
from app.core.ids import new_id
from app.db.types import utcnow

MANUAL_BACKUP_PREFIX = "manual-backups/"
DAILY_BACKUP_PREFIX = "daily-backups/"
BACKUP_PREFIX = MANUAL_BACKUP_PREFIX
BACKUP_SUFFIX = ".db.gz"
CONTENT_TYPE = "application/gzip"
LOCK_TIMEOUT_SECONDS = 30
DAILY_LABEL = "daily"
MANUAL_LABEL = "manual"

BackupKind = Literal["manual", "daily"]


def create_backup(
    b2: B2Client,
    db_path: Path,
    *,
    kind: BackupKind = "manual",
    pre_restore: bool = False,
) -> B2File:
    """Snapshot the live database and upload it. Returns the stored file."""
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    unique = new_id()[:8]  # two backups in the same second must not overwrite each other
    prefix = DAILY_BACKUP_PREFIX if kind == "daily" else MANUAL_BACKUP_PREFIX
    label = f"-pre-restore-{MANUAL_LABEL}" if pre_restore else f"-{kind}"
    name = f"{prefix}beantrack-{stamp}-{unique}{label}{BACKUP_SUFFIX}"
    return b2.upload(name, gzip.compress(_snapshot(db_path)), CONTENT_TYPE)


def list_backups(b2: B2Client) -> list[B2File]:
    """Manual and daily backups, including legacy files under the old shared prefix."""
    files = [
        file
        for prefix in (MANUAL_BACKUP_PREFIX, DAILY_BACKUP_PREFIX)
        for file in b2.list_files(prefix)
        if file.name.endswith(BACKUP_SUFFIX)
    ]
    return sorted(files, key=lambda f: f.uploaded_at, reverse=True)


def prune_daily_backups(b2: B2Client, keep: int) -> list[B2File]:
    """Prune only new daily-folder backups; legacy files are left untouched."""
    daily = sorted(
        (
            file
            for file in b2.list_files(DAILY_BACKUP_PREFIX)
            if file.name.endswith(f"-{DAILY_LABEL}{BACKUP_SUFFIX}")
        ),
        key=lambda file: file.uploaded_at,
        reverse=True,
    )
    stale = daily[max(keep, 0):]
    for file in stale:
        b2.delete(file)
    return stale


def delete_backup(b2: B2Client, file_id: str) -> B2File:
    """Delete one listed backup; files outside the backup prefixes are never looked up."""
    backup = next((f for f in list_backups(b2) if f.id == file_id), None)
    if backup is None:
        raise NotFoundError("Backup not found")
    b2.delete(backup)
    return backup


def restore_backup(b2: B2Client, db_path: Path, name: str) -> tuple[B2File, B2File]:
    """Overwrite the live database with a manual, daily, or legacy backup."""
    valid_prefix = name.startswith((MANUAL_BACKUP_PREFIX, DAILY_BACKUP_PREFIX))
    valid_suffix = name.endswith(BACKUP_SUFFIX)
    valid_daily = name.startswith(DAILY_BACKUP_PREFIX) and name.endswith(
        f"-{DAILY_LABEL}{BACKUP_SUFFIX}"
    )
    if (
        not valid_prefix
        or not valid_suffix
        or ".." in name
        or (name.startswith(DAILY_BACKUP_PREFIX) and not valid_daily)
    ):
        raise InvalidRequestError("Not a recognized backup name")
    restored = next((file for file in list_backups(b2) if file.name == name), None)
    if restored is None:
        raise InvalidRequestError(f"Backup {name} does not exist")

    try:
        data = gzip.decompress(b2.download(name))
    except (OSError, EOFError) as exc:
        raise InvalidRequestError("Backup file is not a valid gzip archive") from exc

    with tempfile.TemporaryDirectory() as tmp:
        snapshot_path = Path(tmp) / "restore.db"
        snapshot_path.write_bytes(data)
        with closing(sqlite3.connect(snapshot_path)) as snapshot:
            _check_restorable(snapshot, db_path)
            safety = create_backup(b2, db_path, kind="manual", pre_restore=True)
            with closing(sqlite3.connect(db_path, timeout=LOCK_TIMEOUT_SECONDS)) as live:
                snapshot.backup(live)
    return restored, safety


def _snapshot(db_path: Path) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "snapshot.db"
        with closing(sqlite3.connect(db_path, timeout=LOCK_TIMEOUT_SECONDS)) as conn:
            conn.execute("VACUUM INTO ?", (str(out),))
        return out.read_bytes()


def _check_restorable(snapshot: sqlite3.Connection, db_path: Path) -> None:
    try:
        result = snapshot.execute("PRAGMA quick_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise InvalidRequestError("Backup is not a SQLite database") from exc
    if not result or result[0] != "ok":
        raise InvalidRequestError("Backup failed SQLite's integrity check")

    with closing(sqlite3.connect(db_path, timeout=LOCK_TIMEOUT_SECONDS)) as live:
        live_version = _schema_version(live)
    snapshot_version = _schema_version(snapshot)
    if snapshot_version != live_version:
        raise ConflictError(
            f"Backup uses database schema {snapshot_version or 'unknown'}, but the app is on "
            f"{live_version or 'unknown'}. Restore it with a matching app version."
        )


def _schema_version(conn: sqlite3.Connection) -> str | None:
    """The Alembic revision recorded in a database, if any."""
    try:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.OperationalError:
        return None
    return str(row[0]) if row else None


def backup_kind(file: B2File) -> BackupKind:
    """Classify by the filename suffix, falling back to manual for legacy files."""
    return "daily" if file.name.endswith(f"-{DAILY_LABEL}{BACKUP_SUFFIX}") else "manual"
