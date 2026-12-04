from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, raiseload

from ..core.matcher import _sizes_equivalent
from ..core.price_guard import filter_marketplace_outliers
from ..database import get_session
from ..models import PriceHistory, Product, StoreProduct
from ..schemas.product import ProductGroupOut, ProductOut
from ..services.search_service import (
    _build_group,
    _store_display_map,
    get_base_unit_qty,
    product_unique_code,
)

router = APIRouter(prefix="/products", tags=["products"])


class ProductSlugOut(BaseModel):
    """Minimal fields the frontend needs to build a slug + sitemap URL."""
    id: int
    name: str
    brand: str | None = None
    category: str
    subcategory: str | None = None


# Declared before /{product_id} so "sitemap" isn't parsed as an int id.
@router.get("/sitemap", response_model=list[ProductSlugOut])
async def products_for_sitemap(session: AsyncSession = Depends(get_session)) -> list[ProductSlugOut]:
    """Every canonical product, minimal fields — powers the Next.js sitemap.

    Capped at 50k URLs (Google's per-sitemap limit) and explicitly avoids the
    Product.store_listings selectin relationship so we never pull listings."""
    res = await session.execute(
        select(Product)
        .options(
            load_only(Product.id, Product.name, Product.brand, Product.category, Product.subcategory),
            raiseload(Product.store_listings),
        )
        .order_by(Product.id)
        .limit(50_000)
    )
    return [
        ProductSlugOut(
            id=p.id, name=p.name, brand=p.brand,
            category=p.category, subcategory=p.subcategory,
        )
        for p in res.scalars().unique().all()
    ]


class PricePointOut(BaseModel):
    day: date
    price: float  # cheapest price recorded that day, across all stores


@router.get("/{product_id}/history", response_model=list[PricePointOut])
async def product_price_history(
    product_id: int = Path(..., ge=1, le=2_147_483_647),
    days: int = Query(180, ge=7, le=730),
    session: AsyncSession = Depends(get_session),
) -> list[PricePointOut]:
    """Cheapest recorded price per day for a canonical product.

    Built from price_history, which appends a row whenever a listing's price
    changes — so days without any change have no point. The UI connects the
    points it gets; sparse early data fills in as the scraper accumulates."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    day = func.date_trunc("day", PriceHistory.observed_at).label("day")
    stmt = (
        select(day, func.min(PriceHistory.price).label("price"))
        .join(StoreProduct, PriceHistory.store_product_id == StoreProduct.id)
        .where(StoreProduct.product_id == product_id)
        .where(PriceHistory.observed_at >= cutoff)
        .group_by(day)
        .order_by(day)
    )
    rows = (await session.execute(stmt)).all()
    return [PricePointOut(day=r.day.date(), price=float(r.price)) for r in rows]


@router.get("/{product_id}", response_model=ProductGroupOut)
async def get_product(
    product_id: int = Path(..., ge=1, le=2_147_483_647),
    session: AsyncSession = Depends(get_session),
) -> ProductGroupOut:
    res = await session.execute(select(Product).where(Product.id == product_id))
    p = res.scalar_one_or_none()
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found")
    display = await _store_display_map(session)
    group = await _build_group(session, p, display)

    # Unify any sibling canonical rows that share the same unique_code (e.g. 5L vs 5000ml)
    # and attach same-bucket alternatives (other brands at the same category/subcategory/size).
    if getattr(p, "category", None):
        sib_res = await session.execute(
            select(Product)
            .where(Product.category == p.category, Product.id != p.id)
            .order_by(Product.id)
            .limit(200)
        )
        siblings = list(sib_res.scalars().unique().all())
        seen_sp_ids = {o.store_product_id for o in group.offerings}
        target_qty = get_base_unit_qty(group.product.size_value, group.product.size_unit)

        for other in siblings:
            other_group = await _build_group(session, other, display)
            if not other_group.offerings:
                continue
            if group.product.unique_code and other_group.product.unique_code == group.product.unique_code:
                for off in other_group.offerings:
                    if off.store_product_id not in seen_sp_ids:
                        seen_sp_ids.add(off.store_product_id)
                        group.offerings.append(off)
            elif (
                other.subcategory == getattr(p, "subcategory", None)
                and other.is_loose == getattr(p, "is_loose", False)
                and _sizes_equivalent(
                    get_base_unit_qty(other_group.product.size_value, other_group.product.size_unit),
                    target_qty,
                )
            ):
                group.alternatives.append(other_group)

        group.offerings = filter_marketplace_outliers(
            group.offerings,
            get_store=lambda o: o.store_name,
            get_price=lambda o: o.price,
            get_in_stock=lambda o: o.in_stock,
        )
        group.offerings.sort(key=lambda o: (not o.in_stock, o.price))
        in_stock = [o for o in group.offerings if o.in_stock]
        cheapest = min(in_stock, key=lambda o: o.price) if in_stock else None
        group.cheapest_price = cheapest.price if cheapest else None
        group.cheapest_store = cheapest.store_display_name if cheapest else None
        group.alternatives.sort(
            key=lambda a: (a.cheapest_price is None, a.cheapest_price if a.cheapest_price is not None else float("inf"))
        )

    return group


@router.get("", response_model=list[ProductOut])
async def list_products(
    category: str | None = Query(None, max_length=64),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> list[ProductOut]:
    stmt = (
        select(Product)
        .options(raiseload(Product.store_listings))
        .order_by(Product.category, Product.name)
        .limit(limit)
    )
    if category:
        stmt = stmt.where(Product.category == category)
    res = await session.execute(stmt)
    return [
        ProductOut(
            id=p.id, name=p.name, brand=p.brand, category=p.category,
            subcategory=p.subcategory,
            size_value=float(p.size_value) if p.size_value else None,
            size_unit=p.size_unit, is_loose=p.is_loose,
            unique_code=product_unique_code(p),
        )
        for p in res.scalars().unique().all()
    ]
