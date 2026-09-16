"""Tests for SDK resilience and zero-crash guarantee when backend is offline."""

import pytest

from db_analyzer_sdk import init_analyzer
from db_analyzer_sdk._internal_config import BACKEND_URL_OVERRIDE_ENV


def test_backend_offline_never_crashes_application(monkeypatch, project_dir):
    """Verify application code executes safely without exceptions even when backend is down."""
    # Point SDK to an unreachable local port via internal override environment variable
    dead_backend_url = "http://127.0.0.1:59999/api/v1"
    monkeypatch.setenv(BACKEND_URL_OVERRIDE_ENV, dead_backend_url)

    client = init_analyzer(
        project_dir=project_dir,
        enabled=True,
        auto_instrument_sqlalchemy=False,
    )

    # Record multiple queries into buffer
    for i in range(10):
        client.record_query(
            raw_sql=f"SELECT * FROM items WHERE id = {i}",
            parameters={"id": i},
            execution_time_ms=1.5,
            call_location_file="app/services.py",
            call_location_line=30,
        )

    # Flushing must NOT throw URLError or any other exception
    try:
        client.flush()
    except Exception as exc:
        pytest.fail(f"SDK flush raised unexpected exception when backend is offline: {exc}")
    finally:
        client.shutdown()
