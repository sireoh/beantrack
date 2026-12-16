"""BeanTrack configuration adapter for the reusable daily backup scheduler."""

import logging

import httpx

from b2_backup import DailyBackupScheduler, next_run
from app.clients.b2 import B2Client
from app.core.config import Settings
from app.services import backups

log = logging.getLogger("uvicorn.error.daily_backup")

__all__ = ["next_run", "run_once", "start_scheduler"]


def run_once(http: httpx.Client, settings: Settings) -> None:
    """Upload one daily database snapshot, then enforce the daily retention count."""
    b2 = B2Client.from_settings(http, settings)
    file = backups.create_backup(b2, settings.database_path, kind="daily")
    log.info("daily backup uploaded: %s (%d bytes)", file.name, file.size)
    for stale in backups.prune_daily_backups(b2, settings.daily_backup_keep):
        log.info("deleted old daily backup: %s", stale.name)


def start_scheduler(
    http: httpx.Client, settings: Settings
) -> DailyBackupScheduler | None:
    """Start scheduled backups only when enabled and B2 credentials are configured."""
    if not settings.daily_backup_enabled:
        return None
    if not settings.b2_configured:
        log.info("daily backup disabled: B2 is not configured")
        return None

    scheduler = DailyBackupScheduler(
        lambda: run_once(http, settings),
        at=settings.daily_backup_time,
        zone=settings.daily_backup_zone,
        logger=log,
    )
    log.info(
        "daily backup scheduled at %s %s, keeping %d",
        settings.daily_backup_time.strftime("%H:%M"),
        settings.daily_backup_timezone,
        settings.daily_backup_keep,
    )
    scheduler.start()
    return scheduler
