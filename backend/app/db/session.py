"""Async engine and session factory (moved from db_com.py, Phase 1, Slice 5).

The DSN now comes from settings().database_url (ported form; functionally identical to the
legacy portless DSN since asyncpg defaults to port 5432). pool_pre_ping + a short connect
timeout are preserved so the app fails fast instead of hanging when the DB is unreachable.
"""

import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

_engine_kwargs = {
    "pool_pre_ping": True,
    "connect_args": {"timeout": 5},  # быстро падать, а не висеть, если БД недоступна
}

# In tests the suite runs across several event loops (Starlette TestClient's portal +
# pytest-asyncio), and a pooled connection bound to one loop can't be reused on another. Use
# NullPool under TESTING so each operation gets a fresh connection — integration tests (TestClient
# routes + direct-engine repo tests) then run reliably in one process. Production keeps the pool.
if os.getenv("TESTING", "").lower() in ("1", "true", "yes"):
    from sqlalchemy.pool import NullPool

    _engine_kwargs["poolclass"] = NullPool

engine = create_async_engine(settings().database_url, **_engine_kwargs)

# Session factory for new code; legacy db_com functions still use AsyncSession(engine) directly.
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
