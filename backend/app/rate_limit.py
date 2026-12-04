"""Lightweight in-process sliding-window rate limiter."""

from __future__ import annotations

import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings

WINDOW_SECONDS = 60.0
# ponytail: single-worker in-memory sliding window capped at 4,096 keys;
# upgrade to Redis sorted-set/token-bucket if API scales beyond one worker.
MAX_BUCKETS = 4096

_BYPASS_PATHS = frozenset({"/", "/healthz"})
_buckets: dict[tuple[str, str], deque[float]] = {}


def reset_rate_limits() -> None:
    """Clear rate-limit counters (used by tests)."""
    _buckets.clear()


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        # Reverse proxies append the observed client IP at the tail; leftmost is spoofable.
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.client.host if request.client else "unknown"


def _bucket_policy(path: str) -> tuple[str, int]:
    if path == "/healthz/db":
        return ("healthz_db", 12)
    if path.startswith("/basket/optimize"):
        return ("basket", 30)
    if path.startswith("/click"):
        return ("click", 60)
    if path.startswith("/admin"):
        return ("admin", 30)
    return ("default", 120)


def _evict_expired(now: float) -> None:
    cutoff = now - WINDOW_SECONDS
    expired = [k for k, dq in _buckets.items() if not dq or dq[-1] < cutoff]
    for k in expired:
        _buckets.pop(k, None)
    while len(_buckets) >= MAX_BUCKETS:
        oldest = next(iter(_buckets))
        _buckets.pop(oldest, None)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not settings().rate_limit_enabled or request.url.path in _BYPASS_PATHS:
            return await call_next(request)

        now = time.monotonic()
        cutoff = now - WINDOW_SECONDS
        ip = _client_ip(request)
        bucket_name, limit = _bucket_policy(request.url.path)
        key = (ip, bucket_name)

        dq = _buckets.get(key)
        if dq is None:
            if len(_buckets) >= MAX_BUCKETS:
                _evict_expired(now)
            dq = deque()
            _buckets[key] = dq

        while dq and dq[0] <= cutoff:
            dq.popleft()

        if len(dq) >= limit:
            return JSONResponse(
                {"detail": "Rate limit exceeded"},
                status_code=429,
                headers={"Retry-After": str(int(WINDOW_SECONDS))},
            )

        dq.append(now)
        return await call_next(request)
