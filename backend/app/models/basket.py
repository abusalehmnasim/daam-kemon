from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class Basket(Base):
    """Unused saved-basket table (client state currently lives in localStorage).

    SECURITY NOTE (L-01): Before exposing API endpoints over this table, do NOT
    look up rows by sequential `id` alone — FastAPI connects as the DB owner
    (bypassing RLS). Use a UUIDv4 token/ID and enforce ownership (`user_id` from
    a verified JWT or signed session) on every read and write.
    """

    __tablename__ = "baskets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str | None] = mapped_column(String)
    session_id: Mapped[str | None] = mapped_column(String)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
