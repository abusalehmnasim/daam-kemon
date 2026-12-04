"""Read-time outlier protection for open-marketplace listings."""

from __future__ import annotations

import statistics
from typing import Callable, Sequence, TypeVar

T = TypeVar("T")

MARKETPLACE_STORES: frozenset[str] = frozenset({"daraz"})
MARKETPLACE_MIN_MEDIAN_RATIO: float = 0.40


def filter_marketplace_outliers(
    items: Sequence[T],
    *,
    get_store: Callable[[T], str],
    get_price: Callable[[T], float],
    get_in_stock: Callable[[T], bool],
) -> list[T]:
    """Drop marketplace listings priced far below curated supermarket consensus.

    Requires at least 2 in-stock first-party supermarket listings before filtering
    any marketplace listing priced under 40% of the supermarket median. Legitimate
    marketplace discounts above that floor are preserved unchanged.
    """
    ref_prices = [
        float(get_price(x))
        for x in items
        if get_in_stock(x) and get_store(x) not in MARKETPLACE_STORES
    ]
    if len(ref_prices) < 2:
        return list(items)

    floor = statistics.median(ref_prices) * MARKETPLACE_MIN_MEDIAN_RATIO
    return [
        x
        for x in items
        if get_store(x) not in MARKETPLACE_STORES
        or not get_in_stock(x)
        or float(get_price(x)) >= floor
    ]
