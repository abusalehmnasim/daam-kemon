"""Outbound click tracking — monetization hook only, no attribution logic yet."""

from __future__ import annotations

import re
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_session
from ..models import OutboundClick, Store, StoreProduct

router = APIRouter(prefix="/click", tags=["click"])

_PREFETCH_MARKERS = ("prefetch", "preview", "prerender")
_SUBRESOURCE_DESTS = frozenset(
    {"image", "script", "style", "font", "audio", "video", "embed", "object"}
)
_SAFE_SESSION_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _effective_port(parsed) -> int | None:
    if parsed.port is not None:
        return parsed.port
    scheme = (parsed.scheme or "").lower()
    if scheme == "http":
        return 80
    if scheme == "https":
        return 443
    return None


def _same_host(url: str, base: str | None) -> bool:
    if not url or not base or "\\" in url:
        return False
    try:
        u = urlparse(url)
        b = urlparse(base)
    except ValueError:
        return False
    if u.scheme.lower() not in ("http", "https"):
        return False
    if u.username is not None or u.password is not None:
        return False
    if not u.hostname or not b.hostname:
        return False
    u_host = u.hostname.lower().removeprefix("www.")
    b_host = b.hostname.lower().removeprefix("www.")
    if u_host != b_host:
        return False
    return u.port is None or u.port == _effective_port(b)


def _is_prefetch(request: Request) -> bool:
    if request.method == "HEAD":
        return True
    for hdr in ("purpose", "sec-purpose", "x-moz"):
        val = request.headers.get(hdr, "").lower()
        if any(marker in val for marker in _PREFETCH_MARKERS):
            return True
    return False


def _is_subresource_request(request: Request) -> bool:
    sec_dest = request.headers.get("sec-fetch-dest", "").strip().lower()
    if sec_dest in _SUBRESOURCE_DESTS:
        return True
    sec_mode = request.headers.get("sec-fetch-mode", "").strip().lower()
    return sec_mode == "no-cors"


def _sanitize_session_id(val: str | None) -> str | None:
    if not val or not _SAFE_SESSION_RE.match(val):
        return None
    return val


def _sanitize_referrer(query_ref: str | None, header_ref: str | None) -> str | None:
    raw = (query_ref or header_ref or "").strip()
    if not raw or len(raw) > 512 or any(ord(c) < 32 for c in raw):
        return None
    if raw.startswith("/"):
        return None if raw.startswith(("//", "/\\")) else raw
    if "\\" in raw:
        return None
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return raw


@router.get("/{store_product_id}")
async def track_click(
    request: Request,
    store_product_id: int = Path(..., ge=1, le=2_147_483_647),
    session_id: str | None = Query(None, max_length=64),
    referrer: str | None = Query(None, max_length=512),
    session: AsyncSession = Depends(get_session),
):
    res = await session.execute(select(StoreProduct).where(StoreProduct.id == store_product_id))
    sp = res.scalar_one_or_none()
    if sp is None:
        raise HTTPException(status_code=404, detail="Listing not found")

    if not _is_prefetch(request) and not _is_subresource_request(request):
        session.add(OutboundClick(
            store_product_id=sp.id,
            store_name=sp.store_name,
            session_id=_sanitize_session_id(session_id),
            referrer=_sanitize_referrer(referrer, request.headers.get("referer")),
        ))
        await session.commit()

    res2 = await session.execute(select(Store).where(Store.name == sp.store_name))
    store = res2.scalar_one_or_none()
    base_url = store.base_url if store else None

    # Validate the scraped product URL: it must be http(s) AND on the store's own
    # domain. A poisoned scrape or tampered URL must not turn /click into an open
    # redirect off our domain. Fall back to the store's base URL otherwise.
    raw_url = sp.store_product_url or ""
    if raw_url.startswith(("http://", "https://")) and _same_host(raw_url, base_url):
        dest = raw_url
    else:
        dest = base_url or "/"

    # If an affiliate template is configured (trusted config), wrap the URL —
    # URL-encoding it so a "?a=1&b=2" product URL can't smuggle extra params
    # into the affiliate host or truncate the landing page.
    target = dest
    if store and store.affiliate_config and dest.startswith("http"):
        template = store.affiliate_config.get("redirect_template")
        if template:
            target = template.replace("{url}", quote(dest, safe=""))

    return RedirectResponse(target, status_code=302)
