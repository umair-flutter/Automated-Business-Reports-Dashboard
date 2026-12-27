"""APScheduler wiring. One hourly tick; per-client local times are handled in jobs.tick()."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import session_scope
from app.services.jobs import tick

log = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None


def _run_tick() -> None:
    with session_scope() as db:
        done = tick(db)
        if done:
            log.info("Scheduler ran: %s", done)


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler:
        return _scheduler
    _scheduler = BackgroundScheduler(timezone="UTC")
    # Every hour at :05, plus once shortly after startup to catch up after downtime.
    _scheduler.add_job(_run_tick, "cron", minute=5, id="tick", max_instances=1, coalesce=True)
    _scheduler.add_job(_run_tick, "date", id="startup-tick")
    _scheduler.start()
    log.info("Scheduler started")
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
