"""Periodic removal of expired login sessions and their cascaded temporary data."""

import logging
import threading

from sqlalchemy.orm import Session, sessionmaker

from app.db.types import utcnow
from app.repositories import sessions as sessions_repo

log = logging.getLogger("uvicorn.error.session_cleanup")
SWEEP_INTERVAL_SECONDS = 24 * 60 * 60


def run_once(factory: sessionmaker[Session]) -> int:
    with factory() as db:
        deleted = sessions_repo.delete_expired(db, utcnow())
    if deleted:
        log.info("removed %d expired login sessions", deleted)
    return deleted


class SessionCleanupScheduler:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="session-cleanup", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                run_once(self._factory)
            except Exception:
                log.exception("expired-session cleanup failed")
            if self._stop.wait(SWEEP_INTERVAL_SECONDS):
                return


def start_scheduler(factory: sessionmaker[Session]) -> SessionCleanupScheduler:
    scheduler = SessionCleanupScheduler(factory)
    scheduler.start()
    return scheduler
