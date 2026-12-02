"""APScheduler wiring. One cheap job: refresh whatever has a new completed session.

Because ingestion only fetches missing, session-bearing ranges, running this every few minutes
costs no provider calls on weekends/holidays or once an instrument is up to date. That gives the
"once-daily post-close refresh" behaviour per exchange without per-exchange cron entries.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.services import calendars
from app.services.ingestion import IngestionService

log = logging.getLogger("fsmi.scheduler")


def build_scheduler(ingestion: IngestionService, interval_minutes: int = 15) -> AsyncIOScheduler:
    sched = AsyncIOScheduler(timezone="UTC")

    async def refresh() -> None:
        try:
            results = await ingestion.refresh_due()
            fetched = sum(1 for r in results.values() if r.status == "fetched")
            failed = sum(1 for r in results.values() if r.status == "failed")
            log.info("refresh_due: %d instruments, %d fetched, %d failed", len(results), fetched, failed)
        except Exception:
            log.exception("refresh_due crashed")

    async def sync_calendars() -> None:
        today = date.today()
        for mic in ("XNZE", "XASX", "XNYS", "XAMS", calendars.FX_MIC):
            calendars.sync_calendar_table(ingestion.conn, mic, today - timedelta(days=30),
                                          today + timedelta(days=365))

    # next_run_time=now: fill the cache at startup instead of waiting a full interval, so a freshly
    # started server does not show an empty watchlist.
    sched.add_job(refresh, "interval", minutes=interval_minutes, id="refresh_due", coalesce=True,
                  max_instances=1, misfire_grace_time=300, next_run_time=datetime.now(UTC))
    sched.add_job(sync_calendars, "cron", hour=3, minute=0, id="sync_calendars", coalesce=True)
    return sched
