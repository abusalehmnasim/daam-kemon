"""API endpoint tests.

These exercise the FastAPI routing layer — URL/query validation, error paths
(404s), and response serialization — without a real database. The DB session
dependency is overridden with a lightweight fake, and the two service functions
that wrap Postgres-specific (pg_trgm) SQL are monkeypatched. Like the rest of
the suite, these tests need no DB and no network.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.database import get_session
from app.main import app
from app.rate_limit import reset_rate_limits
from app.schemas.basket import BasketItemIn, BasketOptimizeResponse
from app.schemas.product import ProductGroupOut, ProductOut
from app.schemas.search import AggregatedGroup


# --------------------------------------------------------------------------- #
# Fake async DB session
# --------------------------------------------------------------------------- #
class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def unique(self):
        return self


class FakeResult:
    """Mimics the slice of the SQLAlchemy Result API the routes use."""

    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return _Scalars(self._rows)

    def all(self):
        return self._rows


class FakeSession:
    """Returns the supplied results in order; falls back to an empty result.

    Empty result => scalar_one_or_none() is None and every list access is [],
    which is exactly what the 404 / empty-list paths need.
    """

    def __init__(self, results=None):
        self._results = list(results or [])

    async def execute(self, *args, **kwargs):
        if self._results:
            return self._results.pop(0)
        return FakeResult()

    def add(self, obj):  # used by /click
        pass

    async def commit(self):  # used by /click
        pass


@pytest.fixture
def client(monkeypatch):
    # Default: every route gets an empty fake session, so nothing ever touches
    # a real engine. Clear REDIS_URL so local .env never hits a real socket.
    monkeypatch.setenv("REDIS_URL", "")
    reset_rate_limits()
    app.dependency_overrides[get_session] = lambda: FakeSession()
    test_client = TestClient(app)
    yield test_client
    reset_rate_limits()
    app.dependency_overrides.clear()


def _use_session(session):
    app.dependency_overrides[get_session] = lambda: session


# --------------------------------------------------------------------------- #
# Meta endpoints
# --------------------------------------------------------------------------- #
def test_root(client):
    res = client.get("/")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_healthz(client):
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_healthz_db(client):
    res = client.get("/healthz/db")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "connected"}


# --------------------------------------------------------------------------- #
# Query / path validation (pure FastAPI, no DB access on the failure path)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "url",
    [
        "/search?limit=0",       # below ge=1
        "/search?limit=201",     # above le=200
        "/products?limit=0",     # below ge=1
        "/products/abc",         # path param must be int
        "/click/abc",            # path param must be int
    ],
)
def test_validation_rejects_bad_params(client, url):
    assert client.get(url).status_code == 422


def test_basket_optimize_requires_body(client):
    # Missing body / missing required `items` => 422
    assert client.post("/basket/optimize").status_code == 422
    assert client.post("/basket/optimize", json={}).status_code == 422
    assert client.post("/basket/optimize", json={"items": "nope"}).status_code == 422


def test_basket_optimize_bounds_inputs(client):
    # >30 items => 422 (DoS guard)
    big = {"items": [{"query": "oil", "quantity": 1} for _ in range(31)]}
    assert client.post("/basket/optimize", json=big).status_code == 422
    # non-positive / oversized quantity => 422
    assert (
        client.post("/basket/optimize", json={"items": [{"query": "oil", "quantity": 0}]}).status_code
        == 422
    )
    assert (
        client.post(
            "/basket/optimize", json={"items": [{"query": "oil", "quantity": 99999}]}
        ).status_code
        == 422
    )
    # fractional quantity => 422 (must be integer count)
    assert (
        client.post(
            "/basket/optimize", json={"items": [{"query": "oil", "quantity": 0.5}]}
        ).status_code
        == 422
    )


def test_click_same_host_guard():
    from app.api.click import _same_host

    assert _same_host("https://chaldal.com/p/5", "https://chaldal.com") is True
    assert _same_host("https://evil.example/x", "https://chaldal.com") is False
    assert _same_host("https://chaldal.com/p", None) is False


# --------------------------------------------------------------------------- #
# Error paths — 404s via empty fake session
# --------------------------------------------------------------------------- #
def test_get_product_not_found(client):
    res = client.get("/products/999999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Product not found"


def test_click_listing_not_found(client):
    res = client.get("/click/999999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Listing not found"


# --------------------------------------------------------------------------- #
# Success paths — serialization with seeded fake session
# --------------------------------------------------------------------------- #
def test_list_stores(client):
    store = SimpleNamespace(
        name="chaldal",
        display_name="Chaldal",
        base_url="https://chaldal.com",
        active=True,
    )
    _use_session(FakeSession([FakeResult(rows=[store])]))

    res = client.get("/stores")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0] == {
        "name": "chaldal",
        "display_name": "Chaldal",
        "base_url": "https://chaldal.com",
        "active": True,
    }


def test_list_stores_empty(client):
    res = client.get("/stores")
    assert res.status_code == 200
    assert res.json() == []


def test_list_products(client):
    product = SimpleNamespace(
        id=1,
        name="Fresh Soybean Oil 5L",
        brand="Fresh",
        category="cooking_oil",
        subcategory="soybean",
        size_value=5.0,
        size_unit="L",
        is_loose=False,
    )
    _use_session(FakeSession([FakeResult(rows=[product])]))

    res = client.get("/products")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0]["id"] == 1
    assert body[0]["name"] == "Fresh Soybean Oil 5L"
    assert body[0]["size_value"] == 5.0


def test_products_sitemap(client):
    products = [
        SimpleNamespace(
            id=1, name="Fresh Soybean Oil 5L", brand="Fresh",
            category="cooking_oil", subcategory="soybean",
        ),
        SimpleNamespace(
            id=2, name="Teer Atta 2kg", brand="Teer",
            category="flour", subcategory="atta",
        ),
    ]
    _use_session(FakeSession([FakeResult(rows=products)]))

    res = client.get("/products/sitemap")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 2
    assert body[0] == {
        "id": 1,
        "name": "Fresh Soybean Oil 5L",
        "brand": "Fresh",
        "category": "cooking_oil",
        "subcategory": "soybean",
    }


def test_product_price_history(client):
    from datetime import datetime, timezone

    rows = [
        SimpleNamespace(day=datetime(2026, 6, 1, tzinfo=timezone.utc), price=955),
        SimpleNamespace(day=datetime(2026, 6, 14, tzinfo=timezone.utc), price=940),
    ]
    _use_session(FakeSession([FakeResult(rows=rows)]))

    res = client.get("/products/7/history")
    assert res.status_code == 200
    body = res.json()
    assert body == [
        {"day": "2026-06-01", "price": 955.0},
        {"day": "2026-06-14", "price": 940.0},
    ]


def test_product_price_history_bounds_days(client):
    assert client.get("/products/7/history?days=1").status_code == 422
    assert client.get("/products/7/history?days=9999").status_code == 422


def test_get_product_found(client, monkeypatch):
    # The found path delegates aggregation to two search_service helpers that
    # issue their own pg_trgm queries — patch them so we test only the route's
    # found-vs-404 branch and serialization.
    group = ProductGroupOut(
        product=ProductOut(
            id=1, name="Fresh Soybean Oil 5L", brand="Fresh",
            category="cooking_oil", subcategory="soybean",
            size_value=5.0, size_unit="L", is_loose=False,
        ),
        offerings=[],
        cheapest_price=890.0,
        cheapest_store="Shwapno",
    )

    async def fake_display_map(session):
        return {}

    async def fake_build_group(session, product, display):
        return group

    monkeypatch.setattr("app.api.products._store_display_map", fake_display_map)
    monkeypatch.setattr("app.api.products._build_group", fake_build_group)
    _use_session(FakeSession([FakeResult(scalar=SimpleNamespace(id=1))]))

    res = client.get("/products/1")
    assert res.status_code == 200
    body = res.json()
    assert body["product"]["id"] == 1
    assert body["cheapest_price"] == 890.0


def test_get_product_unifies_same_unique_code_and_returns_alternatives(client, monkeypatch):
    async def fake_display_map(session):
        return {"chaldal": "Chaldal", "shwapno": "Shwapno", "daraz": "Daraz"}

    monkeypatch.setattr("app.api.products._store_display_map", fake_display_map)

    sp1 = SimpleNamespace(
        id=101, store_name="chaldal", store_product_name="Fresh Soyabean Oil 5L",
        price=895.0, original_price=None, in_stock=True, store_product_url="https://chaldal.com/1",
        image_url=None, delivery_fee=None, match_confidence=1.0, match_method="exact", is_sponsored=False,
    )
    sp2 = SimpleNamespace(
        id=102, store_name="shwapno", store_product_name="Fresh Soybean Oil 5000ml",
        price=880.0, original_price=900.0, in_stock=True, store_product_url="https://shwapno.com/2",
        image_url=None, delivery_fee=None, match_confidence=0.85, match_method="brand", is_sponsored=False,
    )
    sp3 = SimpleNamespace(
        id=103, store_name="daraz", store_product_name="Rupchanda Soybean Oil 5L",
        price=890.0, original_price=None, in_stock=True, store_product_url="https://daraz.com/3",
        image_url=None, delivery_fee=None, match_confidence=1.0, match_method="exact", is_sponsored=False,
    )

    p_main = SimpleNamespace(
        id=1, name="Fresh Soybean Oil 5L", normalized_name="soybean oil",
        brand="fresh", category="cooking_oil", subcategory="soybean",
        size_value=5.0, size_unit="L", base_unit_qty=5000.0, is_loose=False,
        barcode=None, store_listings=[sp1],
    )
    p_dup_unit = SimpleNamespace(
        id=2, name="Fresh Soybean Oil 5000ML", normalized_name="soybean oil",
        brand="fresh", category="cooking_oil", subcategory="soybean",
        size_value=5000.0, size_unit="ML", base_unit_qty=5000.0, is_loose=False,
        barcode=None, store_listings=[sp2],
    )
    p_alt_brand = SimpleNamespace(
        id=3, name="Rupchanda Soybean Oil 5L", normalized_name="soybean oil",
        brand="rupchanda", category="cooking_oil", subcategory="soybean",
        size_value=5.0, size_unit="L", base_unit_qty=5000.0, is_loose=False,
        barcode=None, store_listings=[sp3],
    )

    _use_session(FakeSession([FakeResult(scalar=p_main), FakeResult(rows=[p_dup_unit, p_alt_brand])]))

    res = client.get("/products/1")
    assert res.status_code == 200
    body = res.json()
    assert body["product"]["unique_code"] == "fresh:cooking_oil:soybean:5000ml"
    # Both 5L and 5000ML Fresh listings unified under one product page, sorted cheapest first
    assert [o["store_product_id"] for o in body["offerings"]] == [102, 101]
    assert body["cheapest_price"] == 880.0
    assert body["cheapest_store"] == "Shwapno"
    # Rupchanda 5L surfaced as a same-size alternative brand
    assert len(body["alternatives"]) == 1
    assert body["alternatives"][0]["product"]["brand"] == "rupchanda"



def test_list_categories(client):
    # Empty fake session => zero counts, but the full vocabulary tree still
    # renders. Exercises the real categories_grouped() assembly.
    res = client.get("/categories")
    assert res.status_code == 200
    body = res.json()
    assert len(body) > 0
    first_group = body[0]
    assert "group" in first_group
    assert isinstance(first_group["categories"], list)
    assert first_group["categories"][0]["product_count"] == 0


def test_admin_open_in_dev_without_key(client, monkeypatch):
    # No ADMIN_API_KEY configured + development env => admin routes are open.
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    res = client.get("/admin/scrape_runs")
    assert res.status_code == 200
    assert res.json() == []


def test_admin_fails_closed_in_production_without_key(client, monkeypatch):
    # Forgetting to set the key in production must not expose admin data.
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.get("/admin/scrape_runs").status_code == 503


def test_admin_requires_key_when_configured(client, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")

    # Missing header => 401
    assert client.get("/admin/scrape_runs").status_code == 401
    # Wrong key => 401
    assert client.get(
        "/admin/scrape_runs", headers={"X-Admin-Key": "wrong"}
    ).status_code == 401
    # Correct key => 200
    res = client.get("/admin/scrape_runs", headers={"X-Admin-Key": "s3cret"})
    assert res.status_code == 200
    assert res.json() == []


def test_admin_freshness_also_guarded(client, monkeypatch):
    # The guard is router-level, so every admin route is covered, not just one.
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    assert client.get("/admin/freshness").status_code == 401
    assert client.get(
        "/admin/freshness", headers={"X-Admin-Key": "s3cret"}
    ).status_code == 200


def test_search_endpoint(client, monkeypatch):
    group = AggregatedGroup(
        category="cooking_oil",
        subcategory="soybean",
        display_name="5L Soybean Oil",
        size_value=5.0,
        size_unit="L",
        offerings=[],
        cheapest_price=890.0,
    )

    async def fake_aggregated_search(session, q, **kwargs):
        return ([group], [], "cooking_oil", "5L")

    monkeypatch.setattr("app.api.search.aggregated_search", fake_aggregated_search)

    res = client.get("/search", params={"q": "5L oil"})
    assert res.status_code == 200
    body = res.json()
    assert body["query"] == "5L oil"
    assert body["parsed_category"] == "cooking_oil"
    assert body["parsed_size"] == "5L"
    assert body["total_groups"] == 1
    assert len(body["groups"]) == 1
    assert body["groups"][0]["display_name"] == "5L Soybean Oil"


def test_basket_optimize(client, monkeypatch):
    response = BasketOptimizeResponse(
        single_store=None,
        split=[],
        split_savings=0.0,
        all_single_store=[],
        unresolved_items=["mystery item"],
    )

    async def fake_optimize_basket(session, items, stores):
        return response

    monkeypatch.setattr("app.api.basket.optimize_basket", fake_optimize_basket)

    res = client.post(
        "/basket/optimize",
        json={"items": [{"query": "5L oil", "quantity": 1}], "stores": None},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["split_savings"] == 0.0
    assert body["unresolved_items"] == ["mystery item"]


def test_security_headers_present(client):
    res = client.get("/healthz")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_search_bounds_and_omits_canonical_by_default(client, monkeypatch):
    assert client.get("/search", params={"q": "a" * 121}).status_code == 422
    assert client.get("/search", params={"category": "c" * 65}).status_code == 422

    group = AggregatedGroup(
        category="cooking_oil",
        subcategory="soybean",
        display_name="5L Soybean Oil",
        size_value=5.0,
        size_unit="L",
        offerings=[],
        cheapest_price=890.0,
    )
    pg = ProductGroupOut(
        product=ProductOut(
            id=1, name="Fresh Soybean Oil 5L", brand="fresh",
            category="cooking_oil", subcategory="soybean",
            size_value=5.0, size_unit="L", is_loose=False,
        ),
        offerings=[],
    )

    async def fake_aggregated_search(session, q, **kwargs):
        return ([group], [pg], "cooking_oil", "5L")

    monkeypatch.setattr("app.api.search.aggregated_search", fake_aggregated_search)

    default_res = client.get("/search", params={"q": "5L oil"})
    assert default_res.status_code == 200
    assert default_res.json()["canonical_groups"] == []

    full_res = client.get("/search", params={"q": "5L oil", "include_canonical": "true"})
    assert full_res.status_code == 200
    assert len(full_res.json()["canonical_groups"]) == 1


def test_click_same_host_edge_cases():
    from app.api.click import _same_host

    assert _same_host("HTTPS://WWW.Chaldal.com/p/5", "https://chaldal.com") is True
    assert _same_host("https://evil.chaldal.com/p", "https://chaldal.com") is False
    assert _same_host("https://user:pass@chaldal.com/p", "https://chaldal.com") is False
    assert _same_host("https://evil.com\\@chaldal.com/p", "https://chaldal.com") is False
    assert _same_host("https://chaldal.com:8443/p", "https://chaldal.com") is False


def test_click_bounds_and_skips_prefetch_db_write(client):
    assert client.get("/click/0").status_code == 422
    assert client.get("/click/9999999999").status_code == 422
    assert client.get("/click/1", params={"session_id": "s" * 65}).status_code == 422
    assert client.get("/click/1", params={"referrer": "r" * 513}).status_code == 422

    added = []

    class _TrackingSession(FakeSession):
        def add(self, obj):
            added.append(obj)

    sp = SimpleNamespace(id=1, store_name="chaldal", store_product_url="https://chaldal.com/p/1")
    store = SimpleNamespace(name="chaldal", base_url="https://chaldal.com", affiliate_config={})

    _use_session(_TrackingSession([FakeResult(scalar=sp), FakeResult(scalar=store)]))
    prefetch_res = client.get("/click/1", headers={"Sec-Purpose": "prefetch"}, follow_redirects=False)
    assert prefetch_res.status_code == 302
    assert prefetch_res.headers["location"] == "https://chaldal.com/p/1"
    assert len(added) == 0

    _use_session(_TrackingSession([FakeResult(scalar=sp), FakeResult(scalar=store)]))
    real_res = client.get("/click/1", follow_redirects=False)
    assert real_res.status_code == 302
    assert len(added) == 1


def test_click_skips_subresource_image_forgery_and_sanitizes_metadata(client):
    added = []

    class _TrackingSession(FakeSession):
        def add(self, obj):
            added.append(obj)

    sp = SimpleNamespace(id=1, store_name="chaldal", store_product_url="https://chaldal.com/p/1")
    store = SimpleNamespace(name="chaldal", base_url="https://chaldal.com", affiliate_config={})

    # Embedded <img src="/click/1"> sends Sec-Fetch-Dest: image / Sec-Fetch-Mode: no-cors -> skip DB write.
    _use_session(_TrackingSession([FakeResult(scalar=sp), FakeResult(scalar=store)]))
    img_res = client.get(
        "/click/1",
        headers={"Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors"},
        follow_redirects=False,
    )
    assert img_res.status_code == 302
    assert len(added) == 0

    # Unsafe referrer/session_id are sanitized to None; valid Referer header is preserved.
    _use_session(_TrackingSession([FakeResult(scalar=sp), FakeResult(scalar=store)]))
    bad_meta = client.get(
        "/click/1",
        params={"session_id": "bad session!\n", "referrer": "javascript:alert(1)"},
        headers={"Referer": "https://daam-kemon.vercel.app/search?q=oil"},
        follow_redirects=False,
    )
    assert bad_meta.status_code == 302
    assert len(added) == 1
    assert added[0].session_id is None
    assert added[0].referrer is None

    _use_session(_TrackingSession([FakeResult(scalar=sp), FakeResult(scalar=store)]))
    ok_meta = client.get(
        "/click/1",
        params={"session_id": "sess_abc-123"},
        headers={"Referer": "https://daam-kemon.vercel.app/search?q=oil"},
        follow_redirects=False,
    )
    assert ok_meta.status_code == 302
    assert len(added) == 2
    assert added[1].session_id == "sess_abc-123"
    assert added[1].referrer == "https://daam-kemon.vercel.app/search?q=oil"


@pytest.mark.parametrize("env_val", ["production", "staging", "prod", ""])
def test_admin_fails_closed_for_non_dev_environments(client, monkeypatch, env_val):
    monkeypatch.setenv("ENVIRONMENT", env_val)
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.get("/admin/scrape_runs").status_code == 503


def test_admin_fails_closed_when_environment_unset(client, monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.get("/admin/scrape_runs").status_code == 503


def test_healthz_db_is_rate_limited(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    for _ in range(12):
        assert client.get("/healthz/db").status_code == 200
    blocked = client.get("/healthz/db")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"


def test_admin_redacts_dsn_in_scrape_run_error(client, monkeypatch):
    from datetime import datetime, timezone

    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    run = SimpleNamespace(
        id=1,
        store_name="chaldal",
        status="failed",
        items_scraped=0,
        items_matched=0,
        started_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
        finished_at=None,
        error="connection error: postgresql+asyncpg://u:pw@db.example:5432/postgres",
    )
    _use_session(FakeSession([FakeResult(rows=[run])]))

    res = client.get("/admin/scrape_runs", headers={"X-Admin-Key": "s3cret"})
    assert res.status_code == 200
    err = res.json()[0]["error"]
    assert "pw@db.example" not in err
    assert "[REDACTED_URL]" in err


def test_rate_limit_middleware_uses_rightmost_xff(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    response = BasketOptimizeResponse(
        single_store=None, split=[], split_savings=0.0, all_single_store=[], unresolved_items=[],
    )

    async def fake_opt(session, items, stores):
        return response

    monkeypatch.setattr("app.api.basket.optimize_basket", fake_opt)

    for i in range(30):
        res = client.post(
            "/basket/optimize",
            json={"items": []},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 198.51.100.10"},
        )
        assert res.status_code == 200

    blocked = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={"X-Forwarded-For": "10.0.0.99, 198.51.100.10"},
    )
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"

    other_ip = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={"X-Forwarded-For": "198.51.100.10, 198.51.100.11"},
    )
    assert other_ip.status_code == 200


def test_rate_limit_trusted_proxy_hops_and_shared_secret(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    response = BasketOptimizeResponse(
        single_store=None, split=[], split_savings=0.0, all_single_store=[], unresolved_items=[],
    )

    async def fake_opt(session, items, stores):
        return response

    monkeypatch.setattr("app.api.basket.optimize_basket", fake_opt)

    # With 2 trusted hops (e.g. Cloudflare + Render), parts[-2] is used,
    # ignoring spoofed leftmost IPs while isolating users behind the same edge IP.
    for i in range(30):
        res = client.post(
            "/basket/optimize",
            json={"items": []},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.5, 198.51.100.1"},
        )
        assert res.status_code == 200

    blocked = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={"X-Forwarded-For": "10.0.0.99, 203.0.113.5, 198.51.100.99"},
    )
    assert blocked.status_code == 429

    # Different real client IP behind same edge IP gets its own quota.
    other_client = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={"X-Forwarded-For": "10.0.0.1, 203.0.113.6, 198.51.100.1"},
    )
    assert other_client.status_code == 200

    # Shared-secret proxy headers override XFF only when the secret matches.
    monkeypatch.setenv("PROXY_SHARED_SECRET", "proxy-secret-val")
    spoofed = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={
            "X-Forwarded-For": "203.0.113.5, 198.51.100.1",
            "X-DK-Client-IP": "192.0.2.55",
            "X-DK-Proxy-Secret": "wrong",
        },
    )
    assert spoofed.status_code == 429  # fell back to 203.0.113.5 which is exhausted

    authed_proxy = client.post(
        "/basket/optimize",
        json={"items": []},
        headers={
            "X-Forwarded-For": "203.0.113.5, 198.51.100.1",
            "X-DK-Client-IP": "192.0.2.55",
            "X-DK-Proxy-Secret": "proxy-secret-val",
        },
    )
    assert authed_proxy.status_code == 200


def test_rate_limit_redis_backend_and_fallback(client, monkeypatch):
    import app.rate_limit as rl

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", "redis://fake-redis:6379/0")
    counts: dict[str, int] = {}

    class _FakePipe:
        def __init__(self, fail: bool = False):
            self._key = ""
            self._fail = fail

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def incr(self, key):
            self._key = key

        def expire(self, key, ttl):
            pass

        async def execute(self):
            if self._fail:
                raise ConnectionError("redis down")
            counts[self._key] = counts.get(self._key, 0) + 1
            return [counts[self._key], True]

    class _FakeRedis:
        def __init__(self, fail: bool = False):
            self._fail = fail

        def pipeline(self, transaction=True):
            return _FakePipe(fail=self._fail)

    monkeypatch.setattr(rl, "_get_redis_client", lambda url: _FakeRedis(fail=False))
    for _ in range(12):
        assert client.get("/healthz/db").status_code == 200
    assert client.get("/healthz/db").status_code == 429

    # When Redis errors, fall back cleanly to the in-memory limiter (not 500).
    monkeypatch.setattr(rl, "_get_redis_client", lambda url: _FakeRedis(fail=True))
    assert client.get("/healthz/db").status_code == 200


async def test_basket_optimize_rejects_oversized_stores_and_batches_pids(client):
    assert (
        client.post(
            "/basket/optimize",
            json={"items": [], "stores": ["chaldal"] * 11},
        ).status_code
        == 422
    )

    from app.services.basket_service import optimize_basket

    class _CountingSession(FakeSession):
        def __init__(self, results=None):
            super().__init__(results)
            self.calls = 0

        async def execute(self, *args, **kwargs):
            self.calls += 1
            return await super().execute(*args, **kwargs)

    store = SimpleNamespace(name="chaldal", display_name="Chaldal", delivery_config={}, active=True)
    sp = SimpleNamespace(
        id=10, store_name="chaldal", store_product_name="Oil",
        price=100.0, in_stock=True, match_confidence=1.0,
    )
    p1 = SimpleNamespace(id=1, name="P1", store_listings=[sp])
    p2 = SimpleNamespace(id=2, name="P2", store_listings=[sp])
    sess = _CountingSession([FakeResult(rows=[store]), FakeResult(rows=[p1, p2])])

    await optimize_basket(
        sess,
        [BasketItemIn(product_id=1, quantity=1), BasketItemIn(product_id=2, quantity=2)],
        None,
    )
    assert sess.calls == 2  # 1 store lookup + 1 batched product_id IN(...) lookup


async def test_basket_optimize_batches_query_items():
    from app.services.basket_service import optimize_basket

    class _CountingSession(FakeSession):
        def __init__(self, results=None):
            super().__init__(results)
            self.calls = 0

        async def execute(self, *args, **kwargs):
            self.calls += 1
            return await super().execute(*args, **kwargs)

    store = SimpleNamespace(name="chaldal", display_name="Chaldal", delivery_config={}, active=True)
    sp_oil = SimpleNamespace(
        id=11, store_name="chaldal", store_product_name="Fresh Oil 5L",
        price=900.0, in_stock=True, match_confidence=1.0,
    )
    sp_rice = SimpleNamespace(
        id=12, store_name="chaldal", store_product_name="Miniket Rice 5kg",
        price=400.0, in_stock=True, match_confidence=1.0,
    )
    sp_eggs = SimpleNamespace(
        id=13, store_name="chaldal", store_product_name="12 Brown Eggs",
        price=150.0, in_stock=True, match_confidence=1.0,
    )
    p_oil = SimpleNamespace(
        id=1, name="Oil 5L", category="cooking_oil", subcategory="soybean",
        base_unit_qty=5000.0, store_listings=[sp_oil],
    )
    p_rice = SimpleNamespace(
        id=2, name="Rice 5kg", category="rice", subcategory="miniket",
        base_unit_qty=5000.0, store_listings=[sp_rice],
    )
    p_eggs = SimpleNamespace(
        id=3, name="12 Eggs", category="eggs", subcategory=None,
        base_unit_qty=12.0, store_listings=[sp_eggs],
    )
    sess = _CountingSession([FakeResult(rows=[store]), FakeResult(rows=[p_oil, p_rice, p_eggs])])

    res = await optimize_basket(
        sess,
        [
            BasketItemIn(query="5L soybean oil", quantity=1),
            BasketItemIn(query="miniket rice 5kg", quantity=1),
            BasketItemIn(query="12 eggs", quantity=2),
        ],
        None,
    )
    assert sess.calls == 2  # 1 store lookup + 1 batched query lookup across all 3 items
    assert res.single_store is not None
    assert len(res.single_store.items) == 3
    assert res.single_store.items_subtotal == 1600.0
