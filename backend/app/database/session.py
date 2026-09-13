"""Async Database Engine, Session Factory, and FastAPI Dependency."""

from collections.abc import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.database.base import Base

# ==============================================================================
# Async Engine & Session Factory Configuration
# ==============================================================================
async_engine: AsyncEngine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    future=True,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ==============================================================================
# FastAPI Dependency Injection: get_db
# ==============================================================================
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy database session for request scope.

    Commits on successful completion, rolls back on exceptions, and closes session.
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def create_tables(engine: AsyncEngine | None = None) -> None:
    """Create all database tables using async engine (useful for testing and bootstrapping)."""
    target_engine = engine or async_engine
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def drop_tables(engine: AsyncEngine | None = None) -> None:
    """Drop all database tables using async engine."""
    target_engine = engine or async_engine
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
