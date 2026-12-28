"""
Seed the database with store settings and clear old catalog listings.

Run with:
    python -m seed.seed_data
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database import session_scope
from app.models import Store

logger = logging.getLogger(__name__)


STORES = [
    {
        "name": "shwapno",
        "display_name": "Shwapno",
        "base_url": "https://www.shwapno.com",
        "delivery_config": {"tiers": [{"min": 0, "fee": 70}, {"min": 2000, "fee": 0}]},
        "affiliate_config": {},
    },
    {
        "name": "othoba",
        "display_name": "Othoba",
        "base_url": "https://othoba.com",
        "delivery_config": {"flat": 80},
        "affiliate_config": {},
    },
    {
        "name": "unimart",
        "display_name": "Unimart",
        "base_url": "https://unimart.online",
        "delivery_config": {"flat": 80},
        "affiliate_config": {},
    },
    {
        "name": "daraz",
        "display_name": "Daraz",
        "base_url": "https://www.daraz.com.bd",
        # Daraz delivery is per-seller and promo-heavy; flat 60 is a rough
        # placeholder for the basket optimizer until per-seller fees are modelled.
        "delivery_config": {"flat": 60},
        "affiliate_config": {},
    },
    {
        "name": "agora",
        "display_name": "Agora",
        "base_url": "https://agorasuperstores.com",
        # No delivery-fee schedule found on the live site; flat 70 is a rough
        # placeholder for the basket optimizer, matching Daraz's convention.
        "delivery_config": {"flat": 70},
        "affiliate_config": {},
    },
]


async def seed() -> None:
    async with session_scope() as session:
        # Stores: upsert
        for s in STORES:
            stmt = pg_insert(Store).values(**s).on_conflict_do_update(
                index_elements=["name"],
                set_={"display_name": s["display_name"], "base_url": s["base_url"],
                      "delivery_config": s["delivery_config"], "active": True},
            )
            await session.execute(stmt)

        # Deactivate retired stores (preserves historical listings & price history).
        active_names = [s["name"] for s in STORES]
        await session.execute(
            update(Store)
            .where(Store.name.notin_(active_names))
            .values(active=False)
        )

        logger.info("Initialized stores in the database")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(seed())


if __name__ == "__main__":
    main()
