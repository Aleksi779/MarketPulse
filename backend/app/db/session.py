from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


engine_options = {"echo": settings.sql_echo, "pool_pre_ping": True}
if settings.database_url.startswith(("postgresql+asyncpg://", "postgresql://")):
    engine_options.update({"pool_size": 5, "max_overflow": 5})
    connect_args = {"statement_cache_size": 0}
    if settings.database_ssl_required:
        connect_args["ssl"] = "require"
    engine_options["connect_args"] = connect_args
engine = create_async_engine(settings.database_url, **engine_options)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session

