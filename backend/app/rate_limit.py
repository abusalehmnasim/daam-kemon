"""Sliding-window / Redis-backed rate limiter with proxy-aware client IP extraction."""

from __future__ import annotations

import logging
import secrets
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .security import redact_secrets

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60.0
# ponytail: fallback in-memory sliding window capped at 4,096 keys when REDIS_URL
# is unset or unreachable.
MAX_BUCKETS = 4096

_BYPASS_PATHS = frozenset({"/", "/healthz"})
_buckets: dict[tuple[str, str], deque[float]] = {}
_redis_url: str | None = None
_redis_client: Redis | None = None


def reset_rate_limits() -> None:
    """Clear rate-limit counters and reset cached Redis handle (used by tests)."""
    global _redis_url, _redis_client
    _buckets.clear()
    _redis_url = None
    _redis_client = None


def _get_redis_client(url: str) -> Redis:
    global _redis_url, _redis_client
    if _redis_client is None or _redis_url != url:
        _redis_client = Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        _redis_url = url
    return _redis_client


async def close_rate_limit_redis() -> None:
    """Dispose the rate limiter's Redis client on shutdown."""
    global _redis_url, _redis_client
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Error closing rate-limit Redis client: %s", redact_secrets(str(exc)))
        finally:
            _redis_client = None
            _redis_url = None


async def _check_redis_limit(bucket_name: str, ip: str, limit: int) -> bool | None:
    """Return True if allowed, False if over limit, or None to fall back to memory."""
    url = settings().redis_url
    if not url:
        return None
    slot = int(time.time() // WINDOW_SECONDS)
    key = f"dk:rl:{bucket_name}:{slot}:{ip}"
    try:
        client = _get_redis_client(url)
        async with client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, int(WINDOW_SECONDS) + 2)
            res = await pipe.execute()
        return int(res[0]) <= limit
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis rate limiter unavailable, falling back to memory: %s", redact_secrets(str(exc)))
        return None


def _client_ip(request: Request) -> str:
    proxy_secret = settings().proxy_shared_secret
    if proxy_secret:
        supplied = request.headers.get("x-dk-proxy-secret", "")
        fwd_client = request.headers.get("x-dk-client-ip", "").strip()
        if supplied and secrets.compare_digest(supplied, proxy_secret) and fwd_client:
            return fwd_client[:64]

    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        # Strip trusted trailing proxy hops from the right; leftmost entries remain spoofable.
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            hops = settings().trusted_proxy_hops
            idx = max(0, len(parts) - hops)
            return parts[idx][:64]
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

        ip = _client_ip(request)
        bucket_name, limit = _bucket_policy(request.url.path)

        allowed = await _check_redis_limit(bucket_name, ip, limit)
        if allowed is False:
            return JSONResponse(
                {"detail": "Rate limit exceeded"},
                status_code=429,
                headers={"Retry-After": str(int(WINDOW_SECONDS))},
            )
        if allowed is True:
            return await call_next(request)

        now = time.monotonic()
        cutoff = now - WINDOW_SECONDS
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
