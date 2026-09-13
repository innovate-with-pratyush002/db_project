"""Tests for SQLAlchemy query interception and parameter masking."""

import pytest
from sqlalchemy import create_engine, text

from db_analyzer_sdk import init_analyzer, instrument_engine


def test_sqlalchemy_query_interception_and_masking():
    """Verify SQLAlchemy engine queries are intercepted, timed, and sanitized."""
    # 1. Initialize SDK in test mode without network worker
    client = init_analyzer(
        api_key="dba_test_key",
        backend_url="http://localhost:8000/api/v1",
        enabled=True,
        auto_instrument_sqlalchemy=False,
    )

    # 2. Create in-memory SQLite engine and instrument it
    engine = create_engine("sqlite:///:memory:")
    instrument_engine(engine)

    with engine.connect() as conn:
        conn.execute(
            text("CREATE TABLE test_users (id INT, username TEXT, password TEXT, email TEXT)")
        )
        conn.execute(
            text("INSERT INTO test_users VALUES (1, :username, :password, :email)"),
            {
                "username": "alex",
                "password": "ClearTextPassword456!",
                "email": "alex@example.org",
            },
        )
        conn.commit()

    # 3. Drain queue and verify intercepted queries
    intercepted_queries = []
    while not client._queue.empty():
        intercepted_queries.append(client._queue.get_nowait())

    assert len(intercepted_queries) >= 2 # CREATE TABLE and INSERT

    # Find the INSERT query
    insert_telemetry = next(q for q in intercepted_queries if "INSERT" in q["raw_sql"])
    assert "INSERT INTO test_users" in insert_telemetry["raw_sql"]
    assert insert_telemetry["execution_time_ms"] >= 0.0

    params = insert_telemetry["parameters"]
    assert params["username"] == "alex"
    assert params["password"] == "[REDACTED_SECRET]"
    assert params["email"] == "[REDACTED_EMAIL]"

    # Verify call location captured application frame
    assert insert_telemetry["call_location_file"] is not None
    assert "test_sqlalchemy_capture.py" in insert_telemetry["call_location_file"]
    assert insert_telemetry["call_location_line"] is not None
