# B2 SQLite Backup

A small, reusable Python module for gzip-compressed SQLite backups stored in a private
Backblaze B2 bucket. It supports manual backups, scheduled daily backups, retention pruning,
listing, deletion, and safe restore with an optional application-specific validation callback.
It uses B2's native API through `httpx`; it does not depend on an SDK or a web framework.

## Requirements

- Python 3.11+
- A private Backblaze B2 bucket
- An application key restricted to that bucket, with file read, write, delete, and list access
- `httpx` (installed automatically when the package is installed)

## Install

Copy this `b2_backup/` directory into your project, then install it:

```shell
python -m pip install ./b2_backup
```

Or install the dependency from the source checkout in editable mode:

```shell
python -m pip install -e ./b2_backup
```

Configure the B2 key ID, application key, bucket name, and SQLite database path in your
application's normal configuration system. Keep credentials server-side and use a key limited
to the backup bucket.

## Manual backup and restore

```python
from pathlib import Path

import httpx

from b2_backup import B2Client, SQLiteBackupManager

http = httpx.Client(timeout=30.0)
b2 = B2Client(
    http,
    key_id="your-key-id",
    application_key="your-application-key",
    bucket_name="your-private-bucket",
)
backups = SQLiteBackupManager(
    b2,
    Path("./data/application.sqlite"),
    name_prefix="application",
)

created = backups.create_backup()
print(f"Uploaded {created.name} ({created.size} bytes)")

for item in backups.list_backups():
    print(item.id, item.name, item.uploaded_at)

# Only deletes a file if its B2 ID belongs to one of the configured backup folders.
backups.delete_backup(created.id)

# Restore uploads a safety snapshot before replacing the live database.
# Supply validate_snapshot=... to enforce your application's schema/version rules.
# restored, safety_copy = backups.restore_backup(created.name, validate_snapshot=check_schema)

http.close()
```

`SQLiteBackupManager` uses SQLite's `VACUUM INTO` to make a consistent live snapshot and SQLite's
online backup API for restore. Restore checks the gzip and SQLite integrity, and uploads a
pre-restore safety copy before overwriting the database. The optional validator can reject a
backup before any live data is changed.

## Automatic daily backups

Use the exported `DailyBackupScheduler` to run any backup callback at a local wall-clock time.
The callback should create a daily backup and then prune old daily backups; manual backups are
never pruned by `prune_daily_backups`.

```python
from datetime import time
from zoneinfo import ZoneInfo

from b2_backup import DailyBackupScheduler


def run_daily_backup() -> None:
    backups.create_backup(kind="daily")
    backups.prune_daily_backups(keep=7)


scheduler = DailyBackupScheduler(
    run_daily_backup,
    at=time(3, 0),
    zone=ZoneInfo("UTC"),
)
scheduler.start()

# Call during application shutdown:
# scheduler.stop()
```

Configure the scheduler in the application's lifecycle and stop it during shutdown. The module
uses one background thread, logs failures, and continues trying on the next scheduled day.
Run a single application process unless you provide external coordination; each process would
otherwise start its own scheduler.

## Public API

- `B2Client`: B2 native API authorization, upload, list, download, and delete operations.
- `SQLiteBackupManager`: manual/daily snapshot management and restore.
- `DailyBackupScheduler` and `next_run`: local-time daily scheduling with daylight-saving-aware
  timezone handling.
- `B2Error` subclasses and backup error types: explicit errors for callers to translate into
  their application's own error/HTTP model.
