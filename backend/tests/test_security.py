"""Tests for core security helpers and configuration validation."""

from datetime import timedelta
import pytest
from jose import JWTError

from app.core.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_api_key,
    hash_api_key,
    verify_api_key,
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
