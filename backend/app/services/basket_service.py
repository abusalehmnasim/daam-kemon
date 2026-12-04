"""Translate API basket requests into the optimizer's domain objects, then back."""

from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.basket_optimizer import BasketItem, Offering, optimize
from ..core.normalizer import normalize
from ..core.price_guard import filter_marketplace_outliers
from ..models import Product, Store
from ..schemas.basket import (
    BasketItemIn,
    BasketOptimizeResponse,
    StoreLineItemOut,
    StorePlanOut,
)


async def _batch_resolve_queries(
    session: AsyncSession, raw_queries: list[str]
) -> dict[str, list[Product]]:
    """Batch-resolve query-style basket items in a single DB query.

    Deduplicates normalized specs across all items so a basket with N query
    items costs 1 DB round-trip rather than N sequential queries.
    """
    unique_queries = list(dict.fromkeys(q for q in raw_queries if q))
    if not unique_queries:
        return {}

    SpecKey = tuple[str, str | None, float | None]
    query_to_spec: dict[str, SpecKey | None] = {}
    unique_specs: list[SpecKey] = []
    seen_specs: set[SpecKey] = set()

    for q in unique_queries:
        np = normalize(q)
        if not np.category:
            query_to_spec[q] = None
            continue
        qty = round(float(np.base_unit_qty), 4) if np.base_unit_qty is not None else None
        spec: SpecKey = (np.category, np.subcategory, qty)
        query_to_spec[q] = spec
        if spec not in seen_specs:
            seen_specs.add(spec)
            unique_specs.append(spec)

    if not unique_specs:
        return {q: [] for q in unique_queries}

    clauses = []
    for cat, sub, qty in unique_specs:
        conds = [Product.category == cat]
        if sub:
            conds.append(Product.subcategory == sub)
        if qty is not None:
            conds.append(Product.base_unit_qty.between(qty * 0.95, qty * 1.05))
        clauses.append(and_(*conds))

    stmt = select(Product).where(or_(*clauses)).limit(min(500, 100 * len(unique_specs)))
    res = await session.execute(stmt)
    all_products = list(res.scalars().unique().all())

    by_spec: dict[SpecKey, list[Product]] = {spec: [] for spec in unique_specs}
    for prod in all_products:
        prod_qty = float(prod.base_unit_qty) if getattr(prod, "base_unit_qty", None) is not None else None
        for spec in unique_specs:
            cat, sub, qty = spec
            if len(by_spec[spec]) >= 100:
                continue
            if prod.category != cat:
                continue
            if sub and prod.subcategory != sub:
                continue
            if qty is not None and (prod_qty is None or not (qty * 0.95 <= prod_qty <= qty * 1.05)):
                continue
            by_spec[spec].append(prod)

    return {q: (by_spec[spec] if spec is not None else []) for q, spec in query_to_spec.items()}


async def _stores_info(session: AsyncSession, store_filter: list[str] | None) -> tuple[list[str], dict[str, str], dict[str, dict]]:
    stmt = select(Store).where(Store.active == True)  # noqa: E712
    if store_filter:
        stmt = stmt.where(Store.name.in_(store_filter))
    res = await session.execute(stmt)
    stores = list(res.scalars().all())
    names = [s.name for s in stores]
    display = {s.name: s.display_name for s in stores}
    fees = {s.name: s.delivery_config or {} for s in stores}
    return names, display, fees


async def optimize_basket(
    session: AsyncSession,
    items_in: list[BasketItemIn],
    store_filter: list[str] | None,
) -> BasketOptimizeResponse:
    store_names, store_display, fee_table = await _stores_info(session, store_filter)
    if not store_names:
        return BasketOptimizeResponse(single_store=None, split=[], split_savings=0.0, all_single_store=[])

    domain_items: list[BasketItem] = []
    unresolved: list[str] = []

    requested_pids = sorted({it.product_id for it in items_in if it.product_id is not None})
    pid_map: dict[int, Product] = {}
    if requested_pids:
        pid_res = await session.execute(select(Product).where(Product.id.in_(requested_pids)))
        for prod in pid_res.scalars().unique().all():
            pid_map[prod.id] = prod

    requested_queries = [it.query for it in items_in if it.product_id is None and it.query]
    query_map = await _batch_resolve_queries(session, requested_queries)

    for idx, item in enumerate(items_in):
        # Resolve item -> a set of canonical Products to consider
        products: list[Product] = []
        label: str
        key: str

        if item.product_id is not None:
            p = pid_map.get(item.product_id)
            if p is None:
                unresolved.append(item.query or f"product_id={item.product_id}")
                continue
            products = [p]
            label = p.name
            # Include idx so the same product added as two lines stays two items;
            # a bare "pid:{id}" key collapses them in the optimizer and inflates
            # split savings by silently dropping one unit.
            key = f"pid:{idx}:{p.id}"
        elif item.query:
            products = query_map.get(item.query, [])
            if not products:
                unresolved.append(item.query)
                continue
            label = item.query
            key = f"q:{idx}:{item.query}"
        else:
            unresolved.append("(empty item)")
            continue

        # Collect every in-stock store offering across all resolved products
        offerings: list[Offering] = []
        for p in products:
            for sp in p.store_listings:
                if sp.store_name not in store_names:
                    continue
                offerings.append(Offering(
                    store=sp.store_name,
                    store_product_id=sp.id,
                    store_product_name=sp.store_product_name,
                    unit_price=float(sp.price),
                    in_stock=sp.in_stock,
                    confidence=float(sp.match_confidence) if sp.match_confidence else 1.0,
                ))
        offerings = filter_marketplace_outliers(
            offerings,
            get_store=lambda o: o.store,
            get_price=lambda o: o.unit_price,
            get_in_stock=lambda o: o.in_stock,
        )
        if not offerings:
            unresolved.append(label)
            continue

        domain_items.append(BasketItem(
            key=key,
            label=label,
            quantity=float(item.quantity),
            offerings=offerings,
        ))

    if not domain_items:
        return BasketOptimizeResponse(
            single_store=None, split=[], split_savings=0.0,
            all_single_store=[], unresolved_items=unresolved,
        )

    result = optimize(domain_items, store_names, fee_table)

    def to_plan_out(plan) -> StorePlanOut:
        return StorePlanOut(
            store=plan.store,
            store_display_name=store_display.get(plan.store, plan.store),
            items=[
                StoreLineItemOut(
                    item_key=it.item_key,
                    label=it.label,
                    store_product_id=it.store_product_id,
                    store_product_name=it.store_product_name,
                    unit_price=it.unit_price,
                    quantity=it.quantity,
                    line_total=it.line_total,
                )
                for it in plan.items
            ],
            items_subtotal=round(plan.items_subtotal, 2),
            delivery_fee=round(plan.delivery_fee, 2),
            total=round(plan.total, 2),
            missing_items=plan.missing_items,
        )

    return BasketOptimizeResponse(
        single_store=to_plan_out(result.single_store) if result.single_store else None,
        single_store_incomplete=bool(result.single_store and result.single_store.missing_items),
        split=[to_plan_out(p) for p in result.split],
        split_savings=round(result.split_savings, 2),
        all_single_store=[to_plan_out(p) for p in result.all_single_store],
        unresolved_items=unresolved,
    )
