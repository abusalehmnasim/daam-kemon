"""Daam Kemon API entry point."""

from __future__ import annotations

import logging
import os
import secrets

from fastapi import Depends, FastAPI, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware

from .api import admin, basket, categories, click, products, search, stores
from .config import settings
from .database import dispose, get_session
from .db_diagnostics import fatal_db_hint, log_db_error
from .rate_limit import RateLimitMiddleware, close_rate_limit_redis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)

_dev_docs = settings().is_dev
app = FastAPI(
    title="Daam Kemon API",
    description="Grocery price intelligence for Bangladesh",
    version="0.1.0",
    docs_url="/docs" if _dev_docs else None,
    redoc_url="/redoc" if _dev_docs else None,
    openapi_url="/openapi.json" if _dev_docs else None,
)


class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings().cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)
app.add_middleware(_SecurityHeadersMiddleware)

app.include_router(search.router)
app.include_router(products.router)
app.include_router(basket.router)
app.include_router(stores.router)
app.include_router(click.router)
app.include_router(admin.router)
app.include_router(categories.router)


@app.get("/", tags=["meta"])
async def root() -> dict[str, str]:
    return {"name": "Daam Kemon API", "status": "ok"}


@app.get("/healthz", tags=["meta"])
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/healthz/db", tags=["meta"])
async def healthz_db(
    session: AsyncSession = Depends(get_session),
    x_admin_key: str | None = Header(default=None),
):
    """Lightweight database connectivity check that keeps the pool and DB active."""
    try:
        await session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:  # noqa: BLE001
        diag = log_db_error(logger, "GET /healthz/db failed", exc)
        hint = fatal_db_hint(exc)
        cfg = settings()
        can_see_details = cfg.is_dev or bool(
            cfg.admin_api_key
            and x_admin_key
            and secrets.compare_digest(x_admin_key, cfg.admin_api_key)
        )
        content: dict[str, str] = {"status": "error", "database": "unreachable"}
        if can_see_details:
            if hint:
                content["hint"] = hint
            else:
                content["detail"] = diag
        return JSONResponse(status_code=503, content=content)


@app.on_event("startup")
async def _startup() -> None:
    if settings().environment == "production":
        if os.getenv("ENABLE_SCHEDULER", "false").strip().lower() == "true":
            logger.info("Starting background scraper scheduler in production environment...")
            try:
                from scrapers.scheduler import start_scheduler_in_background
                start_scheduler_in_background()
            except Exception:
                logger.exception("Failed to start scheduler on API startup:")
        else:
            logger.info("Background scraper scheduler is disabled (ENABLE_SCHEDULER!=true)")


@app.on_event("shutdown")
async def _shutdown() -> None:
    await close_rate_limit_redis()
    await dispose()
