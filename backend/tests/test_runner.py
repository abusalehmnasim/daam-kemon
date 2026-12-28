"""Tests for the ingest match/create logic — specifically that persisted
match_confidence/method reflect the real matcher verdict (regression: they were
always 1.0/'exact' because a dead second matcher pass excluded its own product).

No DB: a tiny fake session feeds canned query results into _get_or_create_product.
"""

import argparse
import socket
from contextlib import asynccontextmanager
from types import SimpleNamespace

import scrapers.runner as runner_mod
from app.core.matcher import CandidateProduct, match
from app.core.normalizer import normalize
from app.db_diagnostics import fatal_db_hint
from migrate import fatal_db_hint as migrate_fatal_db_hint
from scrapers.base import RawListing
from scrapers.runner import (
    StoreRunResult,
    _get_or_create_product,
    _is_valid_price,
    _redact_secrets,
    _sanitize_http_url,
    _upsert_store_product,
    main_async,
    run_store,
)


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def unique(self):
        return self


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def scalars(self):
        return _Scalars(self._rows)

    def scalar_one_or_none(self):
        return self._scalar

    def scalar_one(self):
        return self._scalar


class _Session:
    def __init__(self, results):
        self._results = list(results)

    async def execute(self, *args, **kwargs):
        return self._results.pop(0) if self._results else _Result()

    def add(self, obj):
        pass

    async def flush(self):
        pass


async def test_orphan_listing_when_no_category():
    np = normalize("some random thing 500g")
    assert np.category is None
    product, conf, method = await _get_or_create_product(_Session([]), np)
    assert product is None
    assert conf == 0.0
    assert method == "unmatched"


async def test_new_canonical_is_tagged_new():
    np = normalize("Rupchanda Soybean Oil 5L")
    # No existing candidates -> matcher finds nothing -> a fresh canonical is made.
    sess = _Session([_Result(rows=[]), _Result(scalar=None)])
    product, conf, method = await _get_or_create_product(sess, np)
    assert product is not None
    assert conf == 1.0
    assert method == "new"


async def test_matched_product_stores_real_matcher_verdict():
    # Same brand+subcategory+base-qty but different unit -> brand tier (0.85),
    # which is >= the 0.85 ingest threshold so it attaches. The stored confidence
    # must be 0.85/"brand", NOT the old hardcoded 1.0/"exact".
    np = normalize("Rupchanda Soybean Oil 5L")
    fields = dict(
        id=7,
        normalized_name="rupchanda soybean oil",
        brand="rupchanda",
        category="cooking_oil",
        subcategory="soybean",
        size_value=5000,
        size_unit="ML",
        base_unit_qty=5000,
        is_loose=False,
    )
    expected = match(np, [CandidateProduct(**fields)])
    assert expected.product_id == 7 and 0.85 <= expected.confidence < 1.0

    cand = SimpleNamespace(**fields)
    sess = _Session([_Result(rows=[cand]), _Result(scalar=cand)])
    product, conf, method = await _get_or_create_product(sess, np)
    assert product is cand
    assert conf == expected.confidence
    assert method == expected.method


async def test_candidate_cache_skips_repeat_fetches():
    # With a per-run cache, the second listing in the same category must reuse
    # the cached candidate list instead of re-querying products — the per-listing
    # re-fetch was the top egress driver on the free-tier database (Jul 2026).
    np = normalize("Rupchanda Soybean Oil 5L")
    fields = dict(
        id=7,
        normalized_name="rupchanda soybean oil",
        brand="rupchanda",
        category="cooking_oil",
        subcategory="soybean",
        size_value=5000,
        size_unit="ML",
        base_unit_qty=5000,
        is_loose=False,
    )
    cand = SimpleNamespace(**fields)

    class _CountingSession(_Session):
        def __init__(self, results):
            super().__init__(results)
            self.executes = 0

        async def execute(self, *args, **kwargs):
            self.executes += 1
            return await super().execute(*args, **kwargs)

    # Queue: candidate fetch + attach re-select (call 1), attach re-select (call 2).
    sess = _CountingSession([_Result(rows=[cand]), _Result(scalar=cand), _Result(scalar=cand)])
    cache: dict = {}

    p1, _, _ = await _get_or_create_product(sess, np, cache)
    assert p1 is cand
    assert sess.executes == 2  # candidates + attach

    p2, _, _ = await _get_or_create_product(sess, np, cache)
    assert p2 is cand
    assert sess.executes == 3  # attach only — candidates came from the cache

    # A freshly created canonical must land in the cache so later listings in
    # the run can exact-match it.
    np_new = normalize("Fresh Soybean Oil 2L")
    assert np_new.category == "cooking_oil"
    sess2 = _CountingSession([_Result(rows=[]), _Result(scalar=None)])
    cache2: dict = {}
    created, conf, method = await _get_or_create_product(sess2, np_new, cache2)
    assert method == "new"
    assert created.barcode == "fresh:cooking_oil:soybean:2000ml"
    assert any(c.normalized_name == created.normalized_name for c in cache2["cooking_oil"])


async def test_unbranded_commodity_attaches_via_unique_code_across_units():
    # Store 1 had "Deshi Onion 1000gm" (1000 G); Store 2 scrapes "Deshi Onion 1kg" (1 KG).
    # Both share unique_code "commodity:onion:deshi:1000g" and must attach to the same Product.
    np = normalize("Deshi Onion 1kg")
    cand = SimpleNamespace(
        id=99,
        normalized_name="deshi onion",
        brand=None,
        category="onion",
        subcategory="deshi",
        size_value=1000,
        size_unit="G",
        base_unit_qty=1000,
        is_loose=False,
        barcode="commodity:onion:deshi:1000g",
    )
    sess = _Session([_Result(rows=[cand]), _Result(scalar=cand)])
    product, conf, method = await _get_or_create_product(sess, np)
    assert product is cand
    assert conf >= 0.85
    assert method in ("exact", "brand")


def test_is_valid_price_rejects_nonpositive_nan_and_absurd():
    assert _is_valid_price(148.0) is True
    assert _is_valid_price(0.0) is False
    assert _is_valid_price(-5.0) is False
    assert _is_valid_price(float("nan")) is False
    assert _is_valid_price(float("inf")) is False
    assert _is_valid_price(600_000.0) is False
    assert _is_valid_price(None) is False


def test_sanitize_http_url_enforces_scheme_and_host():
    assert _sanitize_http_url("https://cdn.chaldal.com/img.webp", https_only=True) == "https://cdn.chaldal.com/img.webp"
    assert _sanitize_http_url("http://cdn.example/a.jpg", https_only=True) is None
    assert _sanitize_http_url("http://chaldal.com/p/1", https_only=False) == "http://chaldal.com/p/1"
    assert _sanitize_http_url("javascript:alert(1)", https_only=True) is None
    assert _sanitize_http_url("data:image/png;base64,AAA", https_only=True) is None
    assert _sanitize_http_url("/relative.jpg", https_only=True) is None
    assert _sanitize_http_url("https://user:pass@cdn.example/a.jpg", https_only=True) is None


async def test_upsert_updates_url_and_image_url():
    existing = SimpleNamespace(
        id=55,
        price=100.0,
        original_price=None,
        in_stock=True,
        last_seen_at=None,
        store_product_name="Old Name",
        store_product_url="https://chaldal.com/old",
        image_url="https://cdn.chaldal.com/old.jpg",
        is_sponsored=False,
        product_id=1,
        match_confidence=1.0,
        match_method="exact",
    )
    sess = _Session([_Result(scalar=existing)])
    scraper = SimpleNamespace(store_name="chaldal")
    listing = RawListing(
        store_product_id="chaldal:1",
        name="New Name",
        price=100.0,
        url="https://chaldal.com/new",
        image_url="https://cdn.chaldal.com/new.jpg",
        in_stock=True,
    )
    changed = await _upsert_store_product(sess, scraper, listing, 1, 1.0, "exact")
    assert changed is False
    assert existing.store_product_url == "https://chaldal.com/new"
    assert existing.image_url == "https://cdn.chaldal.com/new.jpg"


def test_redact_secrets_masks_database_urls():
    msg = "failed connecting to postgresql+asyncpg://user:s3cret@db.supabase.co:5432/postgres?sslmode=require"
    redacted = _redact_secrets(msg)
    assert "s3cret" not in redacted
    assert "user:" not in redacted
    assert "db.supabase.co" not in redacted
    assert "[REDACTED_URL]" in redacted


def test_fatal_db_hint_detects_paused_supabase_before_enotfound():
    assert migrate_fatal_db_hint is fatal_db_hint
    paused = Exception(
        "asyncpg.exceptions.InternalServerError: (ENOTFOUND) tenant/user postgres.abc not found"
    )
    hint = fatal_db_hint(paused)
    assert hint is not None
    assert "PROJECT IS PAUSED" in hint

    dns_err = socket.gaierror(-2, "Name or service not known")
    assert "DNS" in (fatal_db_hint(dns_err) or "")

    auth_err = Exception("password authentication failed for user postgres")
    assert "Password authentication failed" in (fatal_db_hint(auth_err) or "")


async def test_run_store_zero_items_marks_failed(monkeypatch):
    runs = []

    class _RunSession:
        def add(self, obj):
            runs.append(obj)

        async def flush(self):
            if runs and getattr(runs[-1], "id", None) is None:
                runs[-1].id = 42

        async def execute(self, *args, **kwargs):
            return _Result(scalar=runs[-1])

        async def commit(self):
            pass

    @asynccontextmanager
    async def _fake_session_scope():
        yield _RunSession()

    class _EmptyScraper:
        store_name = "empty_store"

        async def run(self, categories=None):
            if False:
                yield None

    monkeypatch.setattr(runner_mod, "session_scope", _fake_session_scope)
    result = await run_store(_EmptyScraper, categories=None)

    assert result.status == "failed"
    assert result.scraped == 0
    assert result.error and "0 listings" in result.error
    assert runs[-1].status == "failed"
    assert runs[-1].items_scraped == 0


async def test_main_async_returns_nonzero_when_store_fails_or_db_down(monkeypatch):
    alerts: list[tuple[str, str]] = []

    async def _fake_alert(title: str, details: str = "") -> bool:
        alerts.append((title, details))
        return True

    async def _fake_dispose() -> None:
        pass

    async def _preflight_ok() -> str | None:
        return None

    async def _failed_run_store(cls, categories):
        return StoreRunResult("shwapno", "failed", 0, 0, "0 listings")

    monkeypatch.setattr(runner_mod, "send_alert_webhook", _fake_alert)
    monkeypatch.setattr(runner_mod, "dispose", _fake_dispose)
    monkeypatch.setattr(runner_mod, "_preflight_db_check", _preflight_ok)
    monkeypatch.setattr(runner_mod, "run_store", _failed_run_store)

    rc = await main_async(argparse.Namespace(store="shwapno", categories=None))
    assert rc == 1
    assert len(alerts) == 1

    async def _preflight_down() -> str | None:
        return "PROJECT IS PAUSED"

    monkeypatch.setattr(runner_mod, "_preflight_db_check", _preflight_down)
    rc_db = await main_async(argparse.Namespace(store="shwapno", categories=None))
    assert rc_db == 2
    assert len(alerts) == 2


def test_scrapers_registry_excludes_chaldal():
    from scrapers import SCRAPERS

    assert "chaldal" not in SCRAPERS
    assert set(SCRAPERS.keys()) == {"shwapno", "othoba", "unimart", "daraz", "agora"}

