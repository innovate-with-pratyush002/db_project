"""Tests for unauthenticated project registration endpoint (POST /api/v1/projects/register)."""

import logging
import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.database.session import get_db
from tests.conftest import test_db_engine


@pytest.mark.asyncio
async def test_unauthenticated_registration_success(async_client: AsyncClient, caplog):
    """Verify unauthenticated CLI bootstrap registers project, returns plaintext key once, and stores bcrypt hash."""
    caplog.set_level(logging.INFO)

    payload = {"name": "Payment Gateway 2.0"}
    headers = {"X-Client-Fingerprint": "mach_fp_test_123"}

    response = await async_client.post("/api/v1/projects/register", json=payload, headers=headers)
    assert response.status_code == 201

    data = response.json()
    assert "project_id" in data
    assert "api_key" in data
    project_id = data["project_id"]
    raw_api_key = data["api_key"]

    assert raw_api_key.startswith(f"dba_{project_id}_")

    # 1. Verify DB contains bcrypt hash, NEVER raw API key
    async with test_db_engine.connect() as conn:
        result = await conn.execute(
            text("SELECT api_key_hash FROM projects WHERE id = :id"),
            {"id": project_id},
        )
        row = result.fetchone()
        assert row is not None
        hash_val = row[0]
        assert raw_api_key not in hash_val
        assert hash_val.startswith("$2b$") or hash_val.startswith("$2a$")

    # 2. Verify audit logs record project_id, timestamp, and IP, but NEVER the raw API key
    log_text = caplog.text
    assert "CLI project registration audit" in log_text
    assert project_id in log_text
    assert raw_api_key not in log_text

    # 3. Verify the generated API key can immediately authenticate
    auth_res = await async_client.get(
        "/api/v1/projects/verify-auth",
        headers={"X-API-Key": raw_api_key},
    )
    assert auth_res.status_code == 200
    assert auth_res.json()["project_id"] == project_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_name,expected_status",
    [
        ("", (400, 422)),
        ("   ", (400, 422)),
        ("a" * 105, (400, 422)),
        ("<script>alert(1)</script>", 400),
        ("proj; rm -rf /", 400),
        ("../../path_traversal", 400),
        ("drop table users;--", 400),
        ('proj"quoted"', 400),
        ("proj'single'", 400),
    ],
)
async def test_registration_input_validation(async_client: AsyncClient, invalid_name, expected_status):
    """Verify invalid or suspicious project names are rejected."""
    response = await async_client.post(
        "/api/v1/projects/register",
        json={"name": invalid_name},
    )
    if isinstance(expected_status, tuple):
        assert response.status_code in expected_status
    else:
        assert response.status_code == expected_status


@pytest.mark.asyncio
async def test_registration_rate_limiting(async_client: AsyncClient):
    """Verify strict rate limiting (10 requests/hour) blocks the 11th request with 429."""
    # 10 requests allowed
    for i in range(10):
        res = await async_client.post(
            "/api/v1/projects/register",
            json={"name": f"RateLimitProj_{i}"},
        )
        assert res.status_code in (201, 429)

    # The 11th request must be rate limited with HTTP 429
    blocked_res = await async_client.post(
        "/api/v1/projects/register",
        json={"name": "RateLimitProj_11"},
    )
    assert blocked_res.status_code == 429
