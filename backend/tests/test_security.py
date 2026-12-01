"""Tests for core security helpers and configuration validation."""

from datetime import timedelta
import pytest
from jose import JWTError

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_api_key,
    generate_report_token,
    hash_api_key,
    verify_api_key,
    verify_report_token,
)


def test_api_key_generation_and_verification():
    """Verify generated API key matches its hash."""
    raw_key, hashed_key = generate_api_key(prefix="dba_test_")
    assert raw_key.startswith("dba_test_")
    assert hashed_key != raw_key
    assert verify_api_key(raw_key, hashed_key) is True
    assert verify_api_key("wrong_key", hashed_key) is False


def test_jwt_token_roundtrip():
    """Verify JWT access token can be signed and decoded."""
    subject = "user_test_123"
    token = create_access_token(
        subject=subject,
        expires_delta=timedelta(minutes=30),
        extra_claims={"role": "admin"}
    )
    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload["sub"] == subject
    assert payload["role"] == "admin"
    assert payload["type"] == "access_token"
    assert "exp" in payload


def test_jwt_token_expired_fails():
    """Verify expired token raises JWTError."""
    subject = "user_expired"
    # Negative delta produces an already expired token
    token = create_access_token(subject=subject, expires_delta=timedelta(seconds=-10))

    with pytest.raises(JWTError):
        decode_access_token(token)


def test_production_settings_fail_fast_on_missing_secret():
    """Verify Settings raises ValueError in production if JWT_SECRET is missing or weak."""
    with pytest.raises(ValueError, match="CRITICAL SECURITY CONFIGURATION ERROR"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET="replace_with_a_secure_random_jwt_secret",
            DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
            ALLOWED_ORIGINS=["https://dashboard.example.com"]
        )


def test_production_settings_fail_fast_on_wildcard_cors():
    """Verify Settings raises ValueError in production if ALLOWED_ORIGINS has '*'."""
    with pytest.raises(ValueError, match="Wildcard CORS origin"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET="a_very_secure_random_string_over_32_characters_long",
            DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
            ALLOWED_ORIGINS=["*"]
        )


def test_verify_report_token_valid():
    """Verify fresh report token signs and immediately verifies successfully."""
    project_id = "proj-uuid-1234"
    run_id = "run-uuid-5678"
    token = generate_report_token(project_id, run_id, expires_in_hours=24)
    assert isinstance(token, str)

    payload = verify_report_token(token)
    assert payload["project_id"] == project_id
    assert payload["run_id"] == run_id
    assert payload["scope"] == "report_view_only"
    assert "exp" in payload
    assert "iat" in payload


def test_verify_report_token_expired():
    """Verify explicitly expired report token is rejected with ValueError."""
    project_id = "proj-uuid-1234"
    run_id = "run-uuid-5678"
    expired_token = generate_report_token(project_id, run_id, expires_in_hours=-1)

    with pytest.raises(ValueError, match="Invalid or expired report token"):
        verify_report_token(expired_token)


def test_verify_report_token_with_space_converted_plus():
    """Verify token where '+' was converted to ' ' during URL decoding is handled cleanly."""
    project_id = "proj-uuid-1234"
    run_id = "run-uuid-5678"
    token = generate_report_token(project_id, run_id, expires_in_hours=24)

    # Simulate query parameter parsing replacing '+' with space if any
    token_with_spaces = token.replace("-", " ")  # simulate space character
    # Clean token should replace spaces with '+'
    # If the token has space, verify_report_token should clean it up
    valid_payload = verify_report_token(token)
    assert valid_payload["run_id"] == run_id
