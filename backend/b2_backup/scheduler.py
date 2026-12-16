"""A small thread-based daily scheduler for backup callbacks."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)


def next_run(now: datetime, at: time, zone: ZoneInfo) -> datetime:
    """Return the next UTC occurrence of a local wall-clock time, strictly after ``now``."""
    local_now = now.astimezone(zone)
    day = local_now.date()
    while True:
        candidate = datetime.combine(day, at, tzinfo=zone).astimezone(UTC)
        if candidate > now:
            return candidate
        day += timedelta(days=1)


class DailyBackupScheduler:
    """Run a callback once per day at a configured local time.

    Exceptions from a run are logged; the scheduler remains alive and tries again the next day.
    Call :meth:`stop` during application shutdown to wake and join its background thread.
    """

    def __init__(
        self,
        run_backup: Callable[[], None],
        *,
        at: time,
        zone: ZoneInfo,
        logger: logging.Logger | None = None,
    ) -> None:
        self._run_backup = run_backup
        self._at = at
        self._zone = zone
        self._logger = logger or log
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="daily-backup", daemon=True)

    def start(self) -> None:
        """Start the background scheduler thread."""
        self._thread.start()

    def stop(self) -> None:
        """Stop the scheduler and wait briefly for its thread to finish."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            now = datetime.now(UTC)
            at = next_run(now, self._at, self._zone)
            if self._stop.wait((at - now).total_seconds()):
                return
            try:
                self._run_backup()
            except Exception:
                self._logger.exception("scheduled backup failed")
