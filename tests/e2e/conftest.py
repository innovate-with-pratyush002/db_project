"""Pytest fixtures and test environment setup for E2E integration tests."""

import os
import sys
from collections.abc import AsyncGenerator
from pathlib import Path

# Ensure backend, cli, and sdk directories are available on sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
for path_dir in ["backend", "cli", "sdk"]:
    dir_path = str(PROJECT_ROOT / path_dir)
    if dir_path not in sys.path:
        sys.path.insert(0, dir_path)

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Set required environment variables for test execution
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test_super_secure_jwt_secret_key_minimum_32_characters_long"
os.environ["REPORT_LINK_SECRET"] = "test_report_link_secret_key_minimum_32_characters_long!"
os.environ["DB_ENCRYPTION_KEY"] = "K2JNEb4BSLdI-7Axj-63hf5Hu0b2hJZP3-2aF6N9e4c="
os.environ["DATABASE_URL"] = "postgresql+asyncpg://test_user:test_pass@localhost:5432/test_db"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"

from app.database.base import Base
from app.database.session import get_db
from app.main import app

# Shared async in-memory SQLite database for E2E tests
test_db_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
test_db_sessionmaker = async_sessionmaker(
    bind=test_db_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)
test_db_sessionmaker.__test__ = False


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
