from contextlib import asynccontextmanager

from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.dml import Update

import seed.seed_data as seed_mod


def test_seed_stores_excludes_chaldal():
    names = {s["name"] for s in seed_mod.STORES}
    assert "chaldal" not in names
    assert names == {"shwapno", "othoba", "unimart", "daraz", "agora"}


async def test_seed_deactivates_removed_stores(monkeypatch):
    statements = []

    class _FakeSession:
        async def execute(self, stmt):
            statements.append(stmt)

    @asynccontextmanager
    async def _fake_session_scope():
        yield _FakeSession()

    monkeypatch.setattr(seed_mod, "session_scope", _fake_session_scope)
    await seed_mod.seed()

    updates = [s for s in statements if isinstance(s, Update)]
    assert len(updates) == 1
    compiled = updates[0].compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )
    sql = str(compiled).lower()
    assert "update stores set active=false" in sql
    assert "not in" in sql
    assert "'chaldal'" not in sql
    for active_name in ("shwapno", "othoba", "unimart", "daraz", "agora"):
        assert f"'{active_name}'" in sql
