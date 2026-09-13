"""Tests for Backend Query Ingestion Endpoint."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_query_ingest_with_valid_api_key(async_client: AsyncClient):
    """Verify backend accepts telemetry batches with valid project API key."""
    # 1. Create project to obtain valid API key
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Ingestion Test Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    # 2. Ingest telemetry batch
    batch_payload = {
        "queries": [
            {
                "raw_sql": "SELECT * FROM orders WHERE id = $1",
                "parameters": [101],
                "execution_time_ms": 4.2,
                "call_location_file": "app/orders.py",
                "call_location_line": 24,
            },
            {
                "raw_sql": "SELECT * FROM users WHERE email = $1",
                "parameters": ["[REDACTED_EMAIL]"],
                "execution_time_ms": 1.1,
                "call_location_file": "app/auth.py",
                "call_location_line": 68,
            },
        ]
    }

    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json=batch_payload,
        headers={"X-API-Key": api_key},
    )
    assert ingest_res.status_code == 202
    data = ingest_res.json()
    assert data["status"] == "accepted"
    assert data["project_id"] == project_id
    assert data["queries_received"] == 2


@pytest.mark.asyncio
async def test_query_ingest_with_invalid_api_key(async_client: AsyncClient):
    """Verify backend rejects telemetry batches with missing or invalid API keys."""
    batch_payload = {
        "queries": [
            {
                "raw_sql": "SELECT 1",
                "execution_time_ms": 0.5,
            }
        ]
    }

    # Missing key
    res1 = await async_client.post("/api/v1/queries/ingest", json=batch_payload)
    assert res1.status_code == 401

    # Invalid key
    res2 = await async_client.post(
        "/api/v1/queries/ingest",
        json=batch_payload,
        headers={"X-API-Key": "dba_invalid_key_123"},
    )
    assert res2.status_code == 401
