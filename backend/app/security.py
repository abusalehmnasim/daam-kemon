"""Auth and log-redaction helpers."""

from __future__ import annotations

import re
import secrets

from fastapi import Header, HTTPException, status

from .config import settings

_SECRET_URL_RE = re.compile(
    r"(?:postgres(?:ql)?(?:\+[a-z0-9_]+)?|redis(?:s)?|https?)://[^/\s'\"]*:[^@\s'\"]*@\S+",
    re.IGNORECASE,
)
_DSN_RE = re.compile(
    r"(?:postgres(?:ql)?(?:\+[a-z0-9_]+)?|redis(?:s)?)://\S+",
    re.IGNORECASE,
)


def redact_secrets(text: str, max_len: int = 500) -> str:
    """Strip DSNs and embedded URL credentials before persisting or returning error strings."""
    if not text:
        return ""
    masked = _SECRET_URL_RE.sub("[REDACTED_URL]", text)
    masked = _DSN_RE.sub("[REDACTED_DSN]", masked)
    return masked[:max_len]


async def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
    """Require a valid X-Admin-Key header.

    Behaviour by configuration:
      - ADMIN_API_KEY set          -> header must match it (constant-time), else 401.
      - ADMIN_API_KEY unset, dev   -> allowed (local convenience).
      - ADMIN_API_KEY unset, other -> 503, fail closed rather than expose admin
                                      data if ENVIRONMENT is production/staging/unset.
    """
    key = settings().admin_api_key
    if not key:
        if not settings().is_dev:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Admin API key not configured",
            )
        return  # development/test: allow

    if not x_admin_key or not secrets.compare_digest(x_admin_key, key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin API key",
        )
