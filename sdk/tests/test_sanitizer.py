"""Tests for Parameter Sanitizer (Sensitive Key and PII Masking)."""

from db_analyzer_sdk.config import SDKConfig
from db_analyzer_sdk.sanitizer import ParameterSanitizer


def test_sensitive_dictionary_key_masking():
    """Verify parameters matching sensitive keywords (password, token, secret) are redacted."""
    config = SDKConfig()
    sanitizer = ParameterSanitizer(config)

    raw_params = {
        "user_id": 42,
        "username": "johndoe",
        "password": "SuperSecretPassword123!",
        "auth_token": "bearer-token-abc",
        "api_key": "my-secret-api-key",
        "status": "ACTIVE",
    }

    sanitized = sanitizer.sanitize_params(raw_params)

    # Safe parameters remain untouched
    assert sanitized["user_id"] == 42
    assert sanitized["username"] == "johndoe"
    assert sanitized["status"] == "ACTIVE"

    # Sensitive parameters must be redacted
    assert sanitized["password"] == "[REDACTED_SECRET]"
    assert sanitized["auth_token"] == "[REDACTED_SECRET]"
    assert sanitized["api_key"] == "[REDACTED_SECRET]"


def test_pii_email_pattern_masking():
    """Verify email addresses in positional/unnamed parameters are masked."""
    config = SDKConfig()
    sanitizer = ParameterSanitizer(config)

    raw_params = ("johndoe", "john.doe@company.com", 25)
    sanitized = sanitizer.sanitize_params(raw_params)

    assert sanitized[0] == "johndoe"
    assert sanitized[1] == "[REDACTED_EMAIL]"
    assert sanitized[2] == 25


def test_pii_credit_card_pattern_masking():
    """Verify credit card number patterns are masked."""
    config = SDKConfig()
    sanitizer = ParameterSanitizer(config)

    raw_params = ["order_123", "4532 1234 5678 9010", 99.99]
    sanitized = sanitizer.sanitize_params(raw_params)

    assert sanitized[0] == "order_123"
    assert sanitized[1] == "[REDACTED_CARD]"
    assert sanitized[2] == 99.99


def test_nested_container_masking():
    """Verify nested dictionaries and lists are sanitized recursively."""
    config = SDKConfig()
    sanitizer = ParameterSanitizer(config)

    nested_params = {
        "metadata": {
            "credentials": {
                "client_secret": "my-oauth-secret",
                "client_id": "public-app-id",
            },
            "contact": ["support@example.com", "general-info"],
        }
    }

    sanitized = sanitizer.sanitize_params(nested_params)
    assert sanitized["metadata"]["credentials"]["client_secret"] == "[REDACTED_SECRET]"
    assert sanitized["metadata"]["credentials"]["client_id"] == "public-app-id"
    assert sanitized["metadata"]["contact"][0] == "[REDACTED_EMAIL]"
    assert sanitized["metadata"]["contact"][1] == "general-info"
