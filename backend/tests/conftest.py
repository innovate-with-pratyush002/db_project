"""Pytest fixtures and test environment setup."""

import os
import pytest
from httpx import ASGITransport, AsyncClient

# Force testing environment before importing app or settings
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test_super_secure_jwt_secret_key_minimum_32_characters_long"
os.environ["DATABASE_URL"] = "postgresql+asyncpg://test_user:test_pass@localhost:5432/test_db"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000,http://127.0.0.1:3000"

from app.main import app


@pytest.fixture
async def async_client():
    """Async HTTP client for FastAPI testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
