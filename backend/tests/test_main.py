"""Tests for FastAPI entrypoint, middleware, health check, and error safety."""

import pytest
from httpx import AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_health_endpoint(async_client: AsyncClient):
    """Verify /health returns 200 and expected metadata."""
    response = await async_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["project"] == "db-analyzer"
    assert "version" in data


@pytest.mark.asyncio
async def test_security_headers_injected(async_client: AsyncClient):
    """Verify security headers are attached to responses."""
    response = await async_client.get("/health")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("X-XSS-Protection") == "1; mode=block"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "X-Request-ID" in response.headers
    assert "X-Response-Time-MS" in response.headers


@pytest.mark.asyncio
async def test_request_id_propagation(async_client: AsyncClient):
    """Verify incoming X-Request-ID is preserved and echoed."""
    custom_request_id = "test-req-id-12345"
    response = await async_client.get("/health", headers={"X-Request-ID": custom_request_id})
    assert response.headers.get("X-Request-ID") == custom_request_id


@pytest.mark.asyncio
async def test_unhandled_exception_does_not_leak_stack_trace(async_client: AsyncClient):
    """Verify 500 errors never expose internal stack traces or code internals."""

    # Dynamically mount a temporary route that intentionally raises an internal error
    @app.get("/test-raise-internal-error")
    async def raise_error():
        raise RuntimeError("Sensitive internal database connection exception with password=xyz")

    response = await async_client.get("/test-raise-internal-error")
    assert response.status_code == 500
    data = response.json()

    # Verify generic safe error message
    assert "Internal server error" in data["detail"]
    assert "request_id" in data
    # Verify sensitive error details or stack traces are NOT in response
    assert "password" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text
    assert ".py" not in response.text
