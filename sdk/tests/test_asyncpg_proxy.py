"""Tests for asyncpg connection and pool proxy wrappers."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from db_analyzer_sdk import init_analyzer, instrument_asyncpg


@pytest.mark.asyncio
async def test_asyncpg_connection_proxy_interception():
    """Verify asyncpg Connection proxy captures queries and redacts sensitive args."""
    client = init_analyzer(
        api_key="dba_test_key",
        backend_url="http://localhost:8000/api/v1",
        enabled=True,
        auto_instrument_sqlalchemy=False,
    )

    # Mock asyncpg connection
    mock_conn = MagicMock(spec=["fetch", "execute", "fetchrow", "fetchval", "executemany"])
    mock_conn.fetch = AsyncMock(return_value=[{"id": 1, "name": "test"}])
    mock_conn.execute = AsyncMock(return_value="UPDATE 1")

    # Wrap mock connection with SDK proxy
    proxy_conn = instrument_asyncpg(mock_conn)

    # 1. Execute fetch with sensitive token
    results = await proxy_conn.fetch(
        "SELECT * FROM api_tokens WHERE token = $1 AND user_id = $2",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.do_not_leak",
        1001,
    )

    # Result passed through unchanged
    assert results == [{"id": 1, "name": "test"}]
    mock_conn.fetch.assert_called_once()

    # 2. Check telemetry recorded
    assert not client._queue.empty()
    item = client._queue.get_nowait()
    assert "SELECT * FROM api_tokens" in item["raw_sql"]
    assert item["execution_time_ms"] >= 0.0
    assert item["parameters"][0] == "[REDACTED_JWT]"
    assert item["parameters"][1] == 1001
    assert "test_asyncpg_proxy.py" in item["call_location_file"]


@pytest.mark.asyncio
async def test_asyncpg_pool_proxy_acquire():
    """Verify asyncpg Pool proxy wraps acquired connections seamlessly."""
    client = init_analyzer(
        api_key="dba_test_key",
        backend_url="http://localhost:8000/api/v1",
        enabled=True,
        auto_instrument_sqlalchemy=False,
    )

    # Mock raw connection and pool
    raw_conn = MagicMock()
    raw_conn.fetchrow = AsyncMock(return_value={"count": 5})

    mock_pool = MagicMock(spec=["acquire", "close", "terminate"])
    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=raw_conn)
    mock_ctx.__aexit__ = AsyncMock(return_value=None)
    mock_pool.acquire.return_value = mock_ctx

    # Instrument pool
    proxy_pool = instrument_asyncpg(mock_pool)

    # Use acquired connection proxy
    async with proxy_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT count(*) FROM orders WHERE customer_email = $1", "cust@example.com")
        assert row["count"] == 5

    assert not client._queue.empty()
    item = client._queue.get_nowait()
    assert "SELECT count(*) FROM orders" in item["raw_sql"]
    assert item["parameters"][0] == "[REDACTED_EMAIL]"
