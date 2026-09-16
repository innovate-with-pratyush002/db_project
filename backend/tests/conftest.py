"""Pytest fixtures and test environment setup."""

import os
import pytest
from collections.abc import AsyncGenerator
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Force testing environment before importing app or settings
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test_super_secure_jwt_secret_key_minimum_32_characters_long"
os.environ["REPORT_LINK_SECRET"] = "test_report_link_secret_key_minimum_32_characters_long!"
os.environ["DB_ENCRYPTION_KEY"] = "K2JNEb4BSLdI-7Axj-63hf5Hu0b2hJZP3-2aF6N9e4c="
os.environ["DATABASE_URL"] = "postgresql+asyncpg://test_user:test_pass@localhost:5432/test_db"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"

from app.database.base import Base
from app.database.session import get_db
from app.main import app

# Shared async in-memory SQLite database for API tests
test_db_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
test_db_sessionmaker = async_sessionmaker(
    bind=test_db_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency override providing an isolated session on the in-memory test database."""
    async with test_db_sessionmaker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@pytest.fixture(autouse=True)
async def init_test_database():
    """Create all tables in memory before each test and clear after."""
    async with test_db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
    async with test_db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def async_client():
    """Async HTTP client for FastAPI testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
