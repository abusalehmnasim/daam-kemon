"""Tests for the stale-cleanup safety guard, startup scheduler default, and DB health errors."""

from fastapi.testclient import TestClient

import scrapers.scheduler as scheduler_mod
from app.database import get_session
from app.main import _startup, app
from app.rate_limit import reset_rate_limits
from scrapers.scheduler import _stores_safe_to_prune


def test_only_healthy_stores_are_prunable():
    # shwapno scraped 0 (silently broke) -> must NOT be pruned.
    counts = {"chaldal": 500, "shwapno": 0, "daraz": 1200}
    assert _stores_safe_to_prune(counts) == {"chaldal", "daraz"}


def test_no_healthy_stores_prunes_nothing():
    # If every store scraped 0, prune nothing — never wipe the whole catalog.
    assert _stores_safe_to_prune({"shwapno": 0, "othoba": 0}) == set()
    assert _stores_safe_to_prune({}) == set()


async def test_startup_disables_scheduler_by_default(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("ENABLE_SCHEDULER", raising=False)
    called = 0

    def _boom():
        nonlocal called
        called += 1
        return None

    monkeypatch.setattr(scheduler_mod, "start_scheduler_in_background", _boom)
    await _startup()
    assert called == 0


def test_healthz_db_returns_503_with_paused_hint_on_db_error(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("REDIS_URL", "")
    reset_rate_limits()

    class _BrokenSession:
        async def execute(self, *args, **kwargs):
            raise RuntimeError("(ENOTFOUND) tenant/user postgres.abc not found")

    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    try:
        res = TestClient(app).get("/healthz/db")
    finally:
        reset_rate_limits()
        app.dependency_overrides.clear()

    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "error"
    assert body["database"] == "unreachable"
    assert "PROJECT IS PAUSED" in body["hint"]


def test_healthz_db_redacts_details_in_production_unless_admin_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    monkeypatch.setenv("REDIS_URL", "")
    reset_rate_limits()

    class _BrokenSession:
        async def execute(self, *args, **kwargs):
            raise RuntimeError("(ENOTFOUND) tenant/user postgres.abc not found")

    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    try:
        client = TestClient(app)
        public_res = client.get("/healthz/db")
        assert public_res.status_code == 503
        assert public_res.json() == {"status": "error", "database": "unreachable"}

        admin_res = client.get("/healthz/db", headers={"X-Admin-Key": "s3cret"})
        assert admin_res.status_code == 503
        assert "PROJECT IS PAUSED" in admin_res.json()["hint"]
    finally:
        reset_rate_limits()
        app.dependency_overrides.clear()
