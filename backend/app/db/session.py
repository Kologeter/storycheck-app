"""Async engine and session factory (moved from db_com.py, Phase 1, Slice 5).

The DSN now comes from settings().database_url (ported form; functionally identical to the
legacy portless DSN since asyncpg defaults to port 5432). pool_pre_ping + a short connect
timeout are preserved so the app fails fast instead of hanging when the DB is unreachable.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(
    settings().database_url,
    pool_pre_ping=True,
    connect_args={"timeout": 5},  # быстро падать, а не висеть, если БД недоступна
)

# Session factory for new code; legacy db_com functions still use AsyncSession(engine) directly.
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
