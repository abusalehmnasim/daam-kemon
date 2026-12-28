"""
Scraper runner.

Wires a per-store scraper into the database pipeline:

    raw listing
       -> normalize()                  (extract category/brand/size/etc)
       -> find-or-create canonical Product
       -> upsert StoreProduct (link to Product, update price)
       -> append PriceHistory row if price changed

Usage:
    python -m scrapers.runner --store shwapno
    python -m scrapers.runner --store all --categories cooking_oil rice

Exits non-zero if any store run fails entirely; partial failures are logged
but treated as success-with-warnings (status='partial' on scrape_runs).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import urlparse

from sqlalchemy import select, text
from sqlalchemy.orm import load_only, raiseload

from app.core.matcher import CandidateProduct, match
from app.core.normalizer import normalize
from app.database import dispose, session_scope
from app.db_diagnostics import fatal_db_hint, log_db_error, send_alert_webhook
from app.models import PriceHistory, Product, ScrapeRun, StoreProduct
from app.security import redact_secrets as _redact_secrets

from . import SCRAPERS
from .base import RawListing, StoreScraper

logger = logging.getLogger(__name__)

MAX_LISTING_PRICE = 500_000.0


@dataclass(frozen=True, slots=True)
class StoreRunResult:
    """Outcome summary returned by `run_store` so callers never miss failures."""

    store_name: str
    status: str
    scraped: int
    matched: int
    error: str | None = None


def _is_valid_price(price: float | None) -> bool:
    return (
        isinstance(price, (int, float))
        and not isinstance(price, bool)
        and math.isfinite(price)
        and 0 < float(price) <= MAX_LISTING_PRICE
    )


def _sanitize_http_url(
    url: str | None, *, https_only: bool = False, max_len: int = 1024
) -> str | None:
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or len(cleaned) > max_len or any(c.isspace() or ord(c) < 32 for c in cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    allowed = ("https",) if https_only else ("http", "https")
    if parsed.scheme.lower() not in allowed:
        return None
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        return None
    return cleaned


def _to_candidate(p) -> CandidateProduct:
    return CandidateProduct(
        id=p.id,
        normalized_name=p.normalized_name,
        brand=p.brand,
        category=p.category,
        subcategory=p.subcategory,
        size_value=float(p.size_value) if p.size_value else None,
        size_unit=p.size_unit,
        base_unit_qty=float(p.base_unit_qty) if p.base_unit_qty else None,
        is_loose=p.is_loose,
        unique_code=getattr(p, "barcode", None),
    )


async def _get_or_create_product(
    session, np, candidate_cache: dict[str, list[CandidateProduct]] | None = None
) -> tuple[Product | None, float, str]:
    """Find an existing canonical Product that matches `np`, or create one.

    Returns (product, match_confidence, match_method). The confidence/method are
    the *real* matcher verdict — 0.85/"brand", 1.0/"exact", or "new" for a freshly
    created canonical — so the persisted columns are honest and auditable. (This
    used to always store 1.0/"exact" because a redundant second matcher pass in
    the caller excluded the very product it compared against.)

    `candidate_cache` (per scrape run, keyed by category) avoids re-fetching the
    same candidate set for every listing — the fetch used to run once per listing
    (~140k times over 19 days) and was the top egress driver on the free-tier DB.
    Freshly created canonicals are appended so later listings in the run can
    exact-match them. The caller must discard the cache if a savepoint rolls back
    (a cached id could then point at a product whose INSERT was undone).
    """
    if not np.category:
        # Can't decide a category — store as orphan (no product link).
        return None, 0.0, "unmatched"

    if candidate_cache is not None and np.category in candidate_cache:
        candidates = candidate_cache[np.category]
    else:
        # Ingest never reads listings, and Product.store_listings is lazy="selectin"
        # (eager) — without raiseload, every candidate fetch here dragged along ALL
        # listings of ALL candidates (raw payloads included), which is what blew the
        # free-tier egress quota. load_only trims to the fields the matcher reads.
        res = await session.execute(
            select(Product)
            .where(Product.category == np.category)
            .options(
                load_only(
                    Product.id, Product.normalized_name, Product.brand,
                    Product.category, Product.subcategory, Product.size_value,
                    Product.size_unit, Product.base_unit_qty, Product.is_loose,
                    Product.barcode,
                ),
                raiseload(Product.store_listings),
            )
        )
        candidates = [_to_candidate(p) for p in res.scalars().unique().all()]
        if candidate_cache is not None:
            candidate_cache[np.category] = candidates
    result = match(np, candidates)

    # Ingest is stricter than search: only attach the listing to an existing
    # canonical when the match is brand-confident (>= 0.85). Category-tier
    # matches (0.70) would otherwise let unknown brands hijack a famous one's
    # canonical row (real bug: "Starship Soyabean 5L" was attaching to the
    # Rupchanda canonical). New canonicals fragment cleanly and the search-time
    # aggregation re-collapses them under "5L Soybean Oil".
    if result.product_id is not None and result.confidence >= 0.85:
        res = await session.execute(
            select(Product)
            .where(Product.id == result.product_id)
            .options(raiseload(Product.store_listings))
        )
        matched_prod = res.scalar_one()
        if np.unique_code and not getattr(matched_prod, "barcode", None):
            matched_prod.barcode = np.unique_code
        return matched_prod, result.confidence, result.method

    # Unbranded commodity/loose or exact unique_code match across unit notations
    # (e.g. "Deshi Onion 1kg" vs "Deshi Peyaj 1000gm" -> "commodity:onion:deshi:1000g").
    if np.unique_code:
        code_cand = next((c for c in candidates if c.unique_code == np.unique_code), None)
        if code_cand is not None:
            res = await session.execute(
                select(Product)
                .where(Product.id == code_cand.id)
                .options(raiseload(Product.store_listings))
            )
            matched_prod = res.scalar_one()
            if not getattr(matched_prod, "barcode", None):
                matched_prod.barcode = np.unique_code
            same_unit = code_cand.size_unit == np.size_unit
            return matched_prod, (1.0 if same_unit else 0.85), ("exact" if same_unit else "brand")

    # Build a sensible canonical name. We want it readable, not the raw scrape.
    parts = []
    if np.brand:
        parts.append(np.brand.title())
    if np.subcategory:
        parts.append(np.subcategory.title())
    parts.append({
        "cooking_oil": "Oil", "rice": "Rice", "sugar": "Sugar", "eggs": "Eggs",
        "milk": "Milk", "lentils": "Dal", "flour": "Flour",
        "soap": "Soap", "detergent": "Detergent",
        "spices": "Spices", "salt": "Salt", "garam_masala": "Masala",
        "molasses": "Gur", "biscuits": "Biscuits", "noodles": "Noodles",
        "tea": "Tea", "powdered_milk": "Powdered Milk",
    }.get(np.category, np.category.replace("_", " ").title()))
    if np.size_value and np.size_unit:
        v = int(np.size_value) if float(np.size_value).is_integer() else np.size_value
        parts.append(f"{v}{np.size_unit}")
    # Check if a product with the exact same dedupe key attributes already exists
    # to avoid unique constraint violations on product creation.
    dup_stmt = select(Product).where(
        Product.category == np.category,
        Product.subcategory == np.subcategory,
        Product.brand == np.brand,
        Product.size_unit == np.size_unit,
        Product.size_value == np.size_value,
        Product.is_loose == np.is_loose
    ).options(raiseload(Product.store_listings))
    dup_res = await session.execute(dup_stmt)
    existing_dup = dup_res.scalar_one_or_none()
    if existing_dup is not None:
        # Same (brand, subcategory, size, loose) spec by construction — exact.
        # It exists in the DB but wasn't among the candidates (e.g. created by a
        # concurrent process) — add it so later listings match without this detour.
        if candidate_cache is not None:
            candidate_cache.setdefault(np.category, []).append(_to_candidate(existing_dup))
        return existing_dup, 1.0, "exact"

    canonical_name = " ".join(parts)

    product = Product(
        name=canonical_name,
        normalized_name=np.normalized_name,
        brand=np.brand,
        category=np.category,
        subcategory=np.subcategory,
        size_value=np.size_value,
        size_unit=np.size_unit,
        base_unit_qty=np.base_unit_qty,
        is_loose=np.is_loose,
        barcode=np.unique_code,
    )
    session.add(product)
    await session.flush()
    if candidate_cache is not None:
        candidate_cache.setdefault(np.category, []).append(_to_candidate(product))
    # Freshly created from this listing: exact by definition, but tag as "new"
    # so audits can distinguish spawned canonicals from matched ones.
    return product, 1.0, "new"


async def _upsert_store_product(session, scraper: StoreScraper, listing: RawListing,
                                product_id: int | None, confidence: float, method: str) -> bool:
    """Insert or update a StoreProduct. Returns True if the price changed (or is new)."""
    res = await session.execute(
        select(StoreProduct)
        .where(StoreProduct.store_name == scraper.store_name)
        .where(StoreProduct.store_product_id == listing.store_product_id)
        # This path never reads the (lazy="joined") product relationship.
        .options(raiseload(StoreProduct.product))
    )
    existing = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if existing is None:
        sp = StoreProduct(
            product_id=product_id,
            store_name=scraper.store_name,
            store_product_id=listing.store_product_id,
            store_product_name=listing.name,
            store_product_url=listing.url,
            image_url=listing.image_url,
            price=listing.price,
            original_price=listing.original_price,
            in_stock=listing.in_stock,
            match_confidence=confidence,
            match_method=method,
            is_sponsored=bool((listing.raw or {}).get("sponsored", False)),
            raw=listing.raw,
        )
        session.add(sp)
        await session.flush()
        session.add(PriceHistory(store_product_id=sp.id, price=listing.price, in_stock=listing.in_stock))
        return True

    # Round to the DB's NUMERIC(10,2) precision before comparing — otherwise a
    # discount float like 220.00000000000003 never equals the stored 220.00 and
    # we append a phantom "price changed" history row on every single run.
    price_changed = (
        round(float(existing.price), 2) != round(float(listing.price), 2)
        or existing.in_stock != listing.in_stock
    )
    existing.price = listing.price
    existing.original_price = listing.original_price
    existing.in_stock = listing.in_stock
    existing.last_seen_at = now
    existing.store_product_name = listing.name
    if listing.url:
        existing.store_product_url = listing.url
    if listing.image_url is not None:
        existing.image_url = listing.image_url
    existing.is_sponsored = bool((listing.raw or {}).get("sponsored", False))
    if product_id is not None:
        existing.product_id = product_id
        existing.match_confidence = confidence
        existing.match_method = method
    if price_changed:
        session.add(PriceHistory(
            store_product_id=existing.id, price=listing.price, in_stock=listing.in_stock,
        ))
    return price_changed


async def run_store(scraper_cls, categories: list[str] | None) -> StoreRunResult:
    scraper = scraper_cls()
    try:
        async with session_scope() as session:
            run = ScrapeRun(store_name=scraper.store_name, status="running")
            session.add(run)
            await session.flush()
            run_id = run.id
    except Exception as db_exc:  # noqa: BLE001
        diag = log_db_error(
            logger, f"[{scraper.store_name}] failed to create scrape_run in DB", db_exc
        )
        return StoreRunResult(scraper.store_name, "failed", 0, 0, diag)

    scraped = 0
    matched = 0
    error: str | None = None

    try:
        async with session_scope() as session:
            # Per-run candidate cache (category -> matcher candidates); see
            # _get_or_create_product. Discarded wholesale on any per-item error
            # because a savepoint rollback can undo a cached product's INSERT.
            candidate_cache: dict[str, list[CandidateProduct]] = {}
            async for listing in scraper.run(categories=categories):
                scraped += 1
                if not _is_valid_price(listing.price):
                    logger.warning(
                        "[%s] skipping %r: invalid price %r",
                        scraper.store_name, listing.store_product_id, listing.price,
                    )
                    continue
                if not _is_valid_price(listing.original_price) or (
                    listing.original_price is not None and listing.original_price <= listing.price
                ):
                    listing.original_price = None
                listing.url = _sanitize_http_url(listing.url, https_only=False)
                listing.image_url = _sanitize_http_url(listing.image_url, https_only=True)

                np = normalize(listing.name)
                # If the scraper observed a category hint and the normalizer
                # couldn't figure it out from the name alone, trust the hint.
                if not np.category and listing.category_hint:
                    np.category = listing.category_hint  # type: ignore[misc]

                # Each listing runs in its own savepoint so an IntegrityError on
                # one row (e.g. dedupe collision because the normalizer couldn't
                # extract enough attributes) doesn't poison the whole run.
                try:
                    async with session.begin_nested():
                        product, confidence, method = await _get_or_create_product(
                            session, np, candidate_cache)
                        if product is None:
                            await _upsert_store_product(session, scraper, listing, None, 0.0, "unmatched")
                            continue

                        await _upsert_store_product(session, scraper, listing, product.id, confidence, method)
                        matched += 1
                except Exception as per_item_exc:  # noqa: BLE001
                    logger.warning("[%s] skipping %r: %s",
                                   scraper.store_name, listing.store_product_id, per_item_exc)
                    candidate_cache.clear()
                    import sqlalchemy.exc
                    is_conn_err = False
                    if isinstance(per_item_exc, sqlalchemy.exc.PendingRollbackError):
                        is_conn_err = True
                    elif isinstance(per_item_exc, sqlalchemy.exc.DBAPIError):
                        if isinstance(per_item_exc, sqlalchemy.exc.OperationalError):
                            is_conn_err = True
                        else:
                            err_msg = str(per_item_exc).lower()
                            if any(k in err_msg for k in ("connection", "closed", "disconnect", "shutdown")):
                                is_conn_err = True

                    if is_conn_err or not session.is_active:
                        logger.warning("[%s] Database transaction is invalid or connection lost. Resetting session...", scraper.store_name)
                        try:
                            await session.rollback()
                        except Exception as rollback_exc:
                            logger.warning("[%s] Rollback failed: %s", scraper.store_name, rollback_exc)
                    continue

                # Commit every 50 items so a crash mid-run doesn't lose everything.
                if scraped % 50 == 0:
                    await session.commit()

        if scraped == 0:
            status = "failed"
            error = "Scraper returned 0 listings (possible site redesign or anti-bot block)"
            logger.error("[%s] %s", scraper.store_name, error)
        else:
            status = "success"
    except Exception as exc:  # noqa: BLE001
        hint = fatal_db_hint(exc)
        error = log_db_error(logger, f"[{scraper.store_name}] run failed", exc)
        if not hint:
            logger.exception("[%s] run failed stack trace:", scraper.store_name)
        status = "failed"

    final_status = "partial" if (status == "success" and scraped > 0 and matched < scraped) else status
    clean_error = _redact_secrets(error) if error else None

    # Update the run record (guard DB outages so callers still get StoreRunResult).
    try:
        async with session_scope() as session:
            res = await session.execute(select(ScrapeRun).where(ScrapeRun.id == run_id))
            run = res.scalar_one()
            run.finished_at = datetime.now(timezone.utc)
            run.status = final_status
            run.items_scraped = scraped
            run.items_matched = matched
            run.error = clean_error
    except Exception as db_exc:  # noqa: BLE001
        db_diag = log_db_error(
            logger, f"[{scraper.store_name}] failed to persist final scrape_run status", db_exc
        )
        final_status = "failed"
        clean_error = _redact_secrets(f"{clean_error} | {db_diag}" if clean_error else db_diag)

    log_fn = logger.error if final_status == "failed" else logger.info
    log_fn(
        "[%s] done: scraped=%d matched=%d status=%s%s",
        scraper.store_name,
        scraped,
        matched,
        final_status,
        f" error={clean_error}" if clean_error else "",
    )
    return StoreRunResult(scraper.store_name, final_status, scraped, matched, clean_error)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Daam Kemon scrapers")
    p.add_argument("--store", default="all", help="Store key (shwapno/othoba/unimart/daraz/agora) or 'all'")
    p.add_argument("--categories", nargs="*", default=None,
                   help="Optional category filter; defaults to all categories the store supports")
    return p.parse_args(argv)


async def _preflight_db_check() -> str | None:
    """Verify database connectivity before launching Playwright across stores."""
    try:
        async with session_scope() as session:
            await session.execute(text("SELECT 1"))
        return None
    except Exception as exc:  # noqa: BLE001
        return log_db_error(logger, "Scraper pre-flight DB check failed", exc)


def _write_step_summary(results: list[StoreRunResult], preflight_err: str | None = None) -> None:
    """Write a concise Markdown run summary to $GITHUB_STEP_SUMMARY when running in Actions."""
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = ["## Daam Kemon Scraper Run\n"]
    if preflight_err:
        lines.append(f"**ABORTED (Database unreachable):** `{preflight_err}`\n")
    else:
        lines.append("| Store | Status | Scraped | Matched | Error |")
        lines.append("| --- | --- | ---: | ---: | --- |")
        for r in results:
            err = (r.error or "").replace("|", "\\|").replace("\n", " ")[:180]
            lines.append(f"| {r.store_name} | `{r.status}` | {r.scraped} | {r.matched} | {err} |")
        lines.append("")
    try:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError as exc:
        logger.warning("Could not write GITHUB_STEP_SUMMARY: %s", exc)


async def main_async(args: argparse.Namespace) -> int:
    targets: Iterable
    if args.store == "all":
        targets = SCRAPERS.values()
    else:
        if args.store not in SCRAPERS:
            print(f"Unknown store: {args.store}", file=sys.stderr)
            return 2
        targets = [SCRAPERS[args.store]]

    results: list[StoreRunResult] = []
    try:
        preflight_err = await _preflight_db_check()
        if preflight_err:
            _write_step_summary(results, preflight_err=preflight_err)
            await send_alert_webhook(
                "Daam Kemon scraper aborted: database unreachable",
                preflight_err,
            )
            return 2

        for cls in targets:
            try:
                results.append(await run_store(cls, args.categories))
            except Exception as exc:  # noqa: BLE001
                store_name = getattr(cls, "store_name", cls.__name__)
                diag = log_db_error(logger, f"[{store_name}] crashed at top level", exc)
                logger.exception("[%s] top-level crash:", store_name)
                results.append(StoreRunResult(store_name, "failed", 0, 0, diag))

        failed = [r for r in results if r.status == "failed"]
        healthy = len(results) - len(failed)
        summary_log = logger.error if failed else logger.info
        summary_log(
            "Scrape run summary: %d/%d stores succeeded/partial, %d failed",
            healthy,
            len(results),
            len(failed),
        )
        _write_step_summary(results)

        if failed:
            details = "\n".join(
                f"- {r.store_name}: scraped={r.scraped}, error={r.error or 'failed'}"
                for r in failed
            )
            await send_alert_webhook(
                f"Daam Kemon scrape failed for {len(failed)}/{len(results)} store(s)",
                details,
            )
            return 1
        return 0
    finally:
        await dispose()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    args = _parse_args(argv)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
