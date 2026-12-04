"""Shared database error diagnostics and webhook alerting helpers."""

from __future__ import annotations

import logging
import os
import socket

import httpx

from .security import redact_secrets

logger = logging.getLogger(__name__)


def _iter_exception_chain(exc: BaseException) -> list[BaseException]:
    seen: set[int] = set()
    chain: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        chain.append(cur)
        cur = getattr(cur, "orig", None) or getattr(cur, "__cause__", None) or getattr(cur, "__context__", None)
    return chain


def fatal_db_hint(exc: BaseException) -> str | None:
    """Return a human explanation if `exc` is a DB error that retrying won't fix."""
    chain = _iter_exception_chain(exc)
    msg = " | ".join(str(item) for item in chain).lower()

    # Check Supabase pooler "tenant ... not found" BEFORE generic ENOTFOUND so
    # "(ENOTFOUND) tenant/user postgres.<ref> not found" yields the paused-DB hint.
    if "tenant" in msg and "not found" in msg:
        return (
            "Supabase pooler reports tenant/user not found. On Supabase free tier "
            "this almost always means the PROJECT IS PAUSED — resume it in the Supabase "
            "dashboard, then re-run or redeploy. Otherwise double-check DATABASE_URL."
        )

    if any(k in msg for k in ("password authentication failed", "invalidauthorization")):
        return (
            "Password authentication failed — verify credentials in DATABASE_URL "
            "(check whether the database password was rotated)."
        )

    if any(isinstance(item, socket.gaierror) for item in chain) or any(
        s in msg
        for s in (
            "enotfound",
            "getaddrinfo",
            "name or service not known",
            "could not translate host name",
            "nodename nor servname",
        )
    ):
        return (
            "Could not resolve the database host (DNS lookup failed). Verify the "
            "host in DATABASE_URL is correct and the database is provisioned."
        )

    return None


def log_db_error(log: logging.Logger, context: str, exc: BaseException) -> str:
    """Log a redacted DB error with diagnostic hints and return a concise summary."""
    redacted = redact_secrets(str(exc) or exc.__class__.__name__)
    hint = fatal_db_hint(exc)
    if hint:
        log.critical("%s: %s | HINT: %s", context, redacted, hint)
        return f"{redacted} — {hint}"
    log.error("%s: %s", context, redacted)
    return redacted


async def send_alert_webhook(title: str, details: str = "") -> bool:
    """Post a failure alert if ALERT_WEBHOOK_URL or SLACK_WEBHOOK_URL is configured."""
    webhook_url = (
        os.getenv("ALERT_WEBHOOK_URL") or os.getenv("SLACK_WEBHOOK_URL") or ""
    ).strip()
    if not webhook_url:
        return False

    safe_title = redact_secrets(title, max_len=200)
    safe_details = redact_secrets(details, max_len=1400) if details else ""
    text = f":warning: {safe_title}" + (f"\n{safe_details}" if safe_details else "")
    payload = (
        {"content": text}
        if "discord.com/api/webhooks" in webhook_url.lower()
        else {"text": text}
    )

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(webhook_url, json=payload)
            if resp.status_code >= 400:
                logger.warning("Alert webhook returned HTTP %s", resp.status_code)
                return False
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to send alert webhook: %s", redact_secrets(str(exc)))
        return False
