"""Tests for SDK resilience and zero-crash guarantee when backend is offline."""

from db_analyzer_sdk import init_analyzer


def test_backend_offline_never_crashes_application():
    """Verify application code executes safely without exceptions even when backend is down."""
    # Point SDK to an unreachable local port
    dead_backend_url = "http://127.0.0.1:59999/api/v1"

    client = init_analyzer(
        api_key="dba_test_key",
        backend_url=dead_backend_url,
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
