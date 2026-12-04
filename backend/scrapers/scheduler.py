"""
Daam Kemon scrape scheduler.

Runs in its own container and triggers `run_store(...)` for every active store
on a fixed interval. The interval defaults to 6 hours (spec: "every 6-12 hours")
and is configurable via SCRAPE_INTERVAL_HOURS.

Also runs a daily cleanup that drops StoreProduct rows we haven't seen in
STALE_DAYS days, so dropped products fall out of search results.

Run:
    python -m scrapers.scheduler
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import delete, func, select

from app.database import session_scope
from app.db_diagnostics import log_db_error, send_alert_webhook
from app.models import OutboundClick, ScrapeRun, StoreProduct
from app.security import redact_secrets

from . import SCRAPERS
from .runner import StoreRunResult, run_store

logger = logging.getLogger(__name__)


# --- Config -----------------------------------------------------------------

SCRAPE_INTERVAL_HOURS = float(os.getenv("SCRAPE_INTERVAL_HOURS", "6"))
INTER_STORE_DELAY_S   = int(os.getenv("INTER_STORE_DELAY_S", "60"))   # be polite between stores
STALE_DAYS            = int(os.getenv("STALE_DAYS", "7"))
CLICK_RETENTION_DAYS  = int(os.getenv("CLICK_RETENTION_DAYS", "90"))
RUN_ON_STARTUP        = os.getenv("RUN_ON_STARTUP", "true").lower() == "true"


# --- Jobs -------------------------------------------------------------------

async def scrape_all_stores() -> None:
    """Walk every registered scraper, running them serially with a small delay.

    Serial (not concurrent) so we don't slam the network from one IP or trip
    rate limits across stores at the same time. The delay also jitters runs
    against fixed-cadence anti-bot heuristics.
    """
    store_names = list(SCRAPERS.keys())
    random.shuffle(store_names)  # avoid alphabetical predictability
    logger.info("Starting scheduled scrape: %s", store_names)
    results: list[StoreRunResult] = []

    for i, name in enumerate(store_names):
        cls = SCRAPERS[name]
        try:
            results.append(await run_store(cls, categories=None))
        except Exception as exc:  # noqa: BLE001
            diag = log_db_error(logger, f"[{name}] run_store crashed at top level", exc)
            logger.exception("[%s] run_store crash stack trace:", name)
            results.append(StoreRunResult(name, "failed", 0, 0, diag))
        if i < len(store_names) - 1:
            jitter = random.uniform(0, 30)
            await asyncio.sleep(INTER_STORE_DELAY_S + jitter)

    failed = [r for r in results if r.status == "failed"]
    if failed:
        details = "\n".join(
            f"- {r.store_name}: scraped={r.scraped}, error={r.error or 'failed'}"
            for r in failed
        )
        logger.error(
            "Scheduled scrape finished with %d/%d failed store(s):\n%s",
            len(failed),
            len(results),
            details,
        )
        await send_alert_webhook(
            f"Daam Kemon scheduled scrape failed ({len(failed)}/{len(results)} stores)",
            details,
        )
    else:
        logger.info("Scheduled scrape complete (%d stores healthy)", len(results))


def _stores_safe_to_prune(recent_max_scraped: dict[str, int]) -> set[str]:
    """Stores that scraped a healthy (>0) number of items recently.

    Only these may have their stale listings pruned. A store whose scraper
    silently broke (0 items, but the run still records status='success') must
    NEVER have its catalog deleted — because `price_history` cascades on that
    delete, and that dataset cannot be back-filled. This guard is the difference
    between "a store redesigned its HTML" and "we destroyed our own history."
    """
    return {name for name, mx in recent_max_scraped.items() if (mx or 0) > 0}


async def cleanup_stale_listings() -> None:
    """Delete StoreProduct rows not seen in STALE_DAYS days — but only for stores
    that actually scraped something recently, so a silently-broken scraper can't
    wipe a store's catalog (and cascade away its price history)."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=STALE_DAYS)
    window_start = now - timedelta(days=STALE_DAYS)
    try:
        async with session_scope() as session:
            if CLICK_RETENTION_DAYS > 0:
                click_cutoff = now - timedelta(days=CLICK_RETENTION_DAYS)
                click_res = await session.execute(
                    delete(OutboundClick).where(OutboundClick.clicked_at < click_cutoff)
                )
                logger.info(
                    "Cleanup: deleted %s outbound clicks older than %sd",
                    click_res.rowcount, CLICK_RETENTION_DAYS,
                )

            rows = (
                await session.execute(
                    select(ScrapeRun.store_name, func.max(ScrapeRun.items_scraped))
                    .where(ScrapeRun.started_at >= window_start)
                    .group_by(ScrapeRun.store_name)
                )
            ).all()
            healthy = _stores_safe_to_prune({name: (mx or 0) for name, mx in rows})
            if not healthy:
                logger.warning(
                    "Cleanup skipped: no store scraped >0 items since %s — refusing to "
                    "delete listings so a broken scraper can't wipe the catalog.",
                    window_start.isoformat(),
                )
                return
            result = await session.execute(
                delete(StoreProduct)
                .where(StoreProduct.last_seen_at < cutoff)
                .where(StoreProduct.store_name.in_(healthy))
            )
            logger.info(
                "Cleanup: deleted %s stale listings from healthy stores %s",
                result.rowcount, sorted(healthy),
            )
    except Exception as exc:
        log_db_error(logger, "Scheduled stale-listing cleanup failed", exc)
        raise


# --- Entry point ------------------------------------------------------------

_scheduler = None


def start_scheduler_in_background() -> AsyncIOScheduler:
    """Start the APScheduler on the running asyncio event loop."""
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    _scheduler = AsyncIOScheduler(timezone="UTC")

    # Periodic scrape (1h grace window avoids silent APScheduler misfire drops)
    _scheduler.add_job(
        scrape_all_stores,
        trigger=IntervalTrigger(hours=SCRAPE_INTERVAL_HOURS),
        id="scrape_all_stores",
        name=f"Scrape all stores every {SCRAPE_INTERVAL_HOURS}h",
        max_instances=1,            # never overlap with itself
        coalesce=True,
        misfire_grace_time=3600,
    )
    # Daily cleanup at 03:00 UTC (~09:00 BST) — outside likely scrape windows
    _scheduler.add_job(
        cleanup_stale_listings,
        trigger=CronTrigger(hour=3, minute=0),
        id="cleanup_stale_listings",
        name=f"Delete listings unseen for {STALE_DAYS}+ days",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )

    _scheduler.start()
    logger.info("Scheduler started in background. Jobs: %s",
                [{"id": j.id, "next": str(j.next_run_time)} for j in _scheduler.get_jobs()])

    if RUN_ON_STARTUP:
        asyncio.create_task(_kick_initial_run())

    return _scheduler


async def main_async() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    start_scheduler_in_background()

    # Block forever — APScheduler runs as background tasks in the asyncio loop.
    while True:
        await asyncio.sleep(3600)


async def _kick_initial_run() -> None:
    await asyncio.sleep(5)  # let the DB finish coming up if we started in parallel

    # Smart throttle check: only skip if we recently scraped >0 items successfully.
    try:
        async with session_scope() as session:
            from sqlalchemy import text
            result = await session.execute(
                text(
                    "SELECT MAX(finished_at) FROM scrape_runs "
                    "WHERE status IN ('success', 'partial') AND items_scraped > 0"
                )
            )
            last_finished = result.scalar()

        if last_finished:
            # Ensure it is timezone-aware
            if last_finished.tzinfo is None:
                last_finished = last_finished.replace(tzinfo=timezone.utc)
            else:
                last_finished = last_finished.astimezone(timezone.utc)

            elapsed = datetime.now(timezone.utc) - last_finished
            interval = timedelta(hours=SCRAPE_INTERVAL_HOURS)
            if elapsed < interval:
                logger.info("Skipping startup scrape: last successful run was %s ago (threshold is %s)", elapsed, interval)
                return
    except Exception as check_err:  # noqa: BLE001
        log_db_error(logger, "Startup scrape throttle check failed (proceeding with startup run)", check_err)

    logger.info("Running initial scrape on startup (RUN_ON_STARTUP=true)")
    try:
        await scrape_all_stores()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Initial scrape failed: %s", redact_secrets(str(exc)))


def main() -> None:
    try:
        asyncio.run(main_async())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
