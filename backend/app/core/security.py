"""Security Utilities: API Key Hashing, JWT Tokens, and Rate Limiting.

Provides robust cryptography helpers for:
1. CLI-to-backend authentication via bcrypt-hashed API keys.
2. Dashboard-to-backend authentication via signed JWT access tokens.
3. SlowAPI rate-limiting initialization.
"""

import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from slowapi import Limiter
from slowapi.util import get_remote_address

import logging
from app.core.config import settings

logger = logging.getLogger("app.core.security")

# ==============================================================================
# 1. Rate Limiting Setup (SlowAPI)
# ==============================================================================
# Default global limit: 120 requests/minute per client IP
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["120/minute"],
    headers_enabled=True,
    storage_uri="memory://"
)


# ==============================================================================
# 2. API Key Generation, Hashing & Verification (CLI Authentication)
# ==============================================================================
def generate_api_key(prefix: str = "dba_") -> tuple[str, str]:
    """Generate a high-entropy API key and its bcrypt hash.

    Returns:
        tuple[str, str]: (raw_secret_key, hashed_key)
        The raw_secret_key is shown ONLY ONCE to the user during project init.
        The hashed_key is stored in the database.
    """
    random_bytes = secrets.token_urlsafe(32)
    raw_key = f"{prefix}{random_bytes}"
    hashed_key = hash_api_key(raw_key)
    return raw_key, hashed_key


def hash_api_key(api_key: str) -> str:
    """Hash an API key using bcrypt with salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed_bytes = bcrypt.hashpw(api_key.encode("utf-8")[:72], salt)
    return hashed_bytes.decode("utf-8")


def verify_api_key(plain_api_key: str, hashed_api_key: str) -> bool:
    """Verify a plain API key against its bcrypt hash in constant time."""
    try:
        return bcrypt.checkpw(
            plain_api_key.encode("utf-8")[:72],
            hashed_api_key.encode("utf-8")
        )
    except Exception:
        return False


def hash_password(password: str) -> str:
    """Hash a user password using bcrypt with salt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed_bytes = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed_bytes.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its bcrypt hash in constant time."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8")
        )
    except Exception:
        return False


# ==============================================================================
# 3. JWT Token Helpers (Dashboard Authentication)
# ==============================================================================
def create_access_token(
    subject: str | Any,
    expires_delta: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None
) -> str:
    """Create a short-lived signed JWT access token (~15 minutes)."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        # Default short-lived access token: 15 minutes
        expire = now + timedelta(minutes=15)

    to_encode: dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access_token"
    }

    if extra_claims:
        to_encode.update(extra_claims)

    secret = settings.JWT_SECRET or "dev_fallback_secret_key"
    encoded_jwt = jwt.encode(to_encode, secret, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT access token.

    Raises:
        JWTError: If token signature is invalid, expired, or wrong type.
    """
    secret = settings.JWT_SECRET or "dev_fallback_secret_key"
    payload = jwt.decode(
        token,
        secret,
        algorithms=[settings.JWT_ALGORITHM],
        options={"verify_exp": True, "verify_sub": True}
    )
    if payload.get("type") != "access_token":
        raise JWTError("Invalid token type: expected access_token")
    return payload


def create_refresh_token(
    subject: str | Any,
    expires_delta: timedelta | None = None
) -> str:
    """Create a long-lived signed JWT refresh token (default 7 days)."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(days=7)

    to_encode: dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "refresh_token"
    }

    secret = settings.JWT_SECRET or "dev_fallback_secret_key"
    encoded_jwt = jwt.encode(to_encode, secret, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt


def decode_refresh_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT refresh token.

    Raises:
        JWTError: If token signature is invalid, expired, or wrong type.
    """
    secret = settings.JWT_SECRET or "dev_fallback_secret_key"
    payload = jwt.decode(
        token,
        secret,
        algorithms=[settings.JWT_ALGORITHM],
        options={"verify_exp": True, "verify_sub": True}
    )
    if payload.get("type") != "refresh_token":
        raise JWTError("Invalid token type: expected refresh_token")
    return payload


# ==============================================================================
# 4. Target Database Credential Encryption (Fernet / AES-128-CBC)
# Never store database passwords or connection URLs in plaintext!
# ==============================================================================
def generate_fernet_key() -> str:
    """Generate a new 32-byte url-safe base64 Fernet encryption key."""
    return Fernet.generate_key().decode("utf-8")


def get_fernet(key: str | None = None) -> Fernet:
    """Retrieve initialized Fernet cipher instance from key or settings."""
    encryption_key = key or settings.DB_ENCRYPTION_KEY
    if not encryption_key:
        raise ValueError(
            "CRITICAL SECURITY ERROR: Database encryption key is missing or not configured."
        )
    return Fernet(encryption_key.encode("utf-8"))


def encrypt_string(plain_text: str, key: str | None = None) -> str:
    """Encrypt a plaintext string using Fernet.

    Returns:
        str: URL-safe base64-encoded ciphertext string.
    """
    if plain_text is None:
        return None
    fernet = get_fernet(key)
    encrypted_bytes = fernet.encrypt(plain_text.encode("utf-8"))
    return encrypted_bytes.decode("utf-8")


def decrypt_string(cipher_text: str, key: str | None = None) -> str:
    """Decrypt a Fernet ciphertext back to plaintext.

    Raises:
        InvalidToken: If key is invalid or ciphertext was corrupted/tampered with.
    """
    if cipher_text is None:
        return None
    fernet = get_fernet(key)
    decrypted_bytes = fernet.decrypt(cipher_text.encode("utf-8"))
    return decrypted_bytes.decode("utf-8")


def encrypt_json(data: Any, key: str | None = None) -> str:
    """Serialize a dictionary/object to JSON and encrypt it."""
    if data is None:
        return None
    json_str = json.dumps(data)
    return encrypt_string(json_str, key=key)


def decrypt_json(cipher_text: str, key: str | None = None) -> Any:
    """Decrypt a Fernet ciphertext and deserialize JSON back to Python object."""
    if cipher_text is None:
        return None
    json_str = decrypt_string(cipher_text, key=key)
    return json.loads(json_str)


# ==============================================================================
# 5. Magic-Link Report Token Helpers (View-Only Reports)
# ==============================================================================
def generate_report_token(
    project_id: str,
    analysis_run_id: str,
    expires_in_hours: int = 24,
) -> str:
    """Generate a signed JWT magic-link token for view-only report access.

    Uses dedicated REPORT_LINK_SECRET so report-link tokens and full-login tokens
    can never be confused or reused for each other's purpose.
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(hours=expires_in_hours)

    to_encode: dict[str, Any] = {
        "project_id": str(project_id),
        "run_id": str(analysis_run_id),
        "scope": "report_view_only",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }

    secret = settings.REPORT_LINK_SECRET or "dev_only_report_link_secret_key_minimum_32_chars_long!"
    return jwt.encode(to_encode, secret, algorithm=settings.JWT_ALGORITHM)


def verify_report_token(token: str) -> dict[str, Any]:
    """Validate a signed JWT magic-link report token.

    Validates signature, expiry, and scope == 'report_view_only'.

    Returns:
        dict[str, Any] containing project_id, run_id, and scope.

    Raises:
        ValueError: If token signature is invalid, expired, or has wrong scope.
    """
    clean_token = token.strip().replace(" ", "+")
    secret = settings.REPORT_LINK_SECRET or "dev_only_report_link_secret_key_minimum_32_chars_long!"
    try:
        payload = jwt.decode(
            clean_token,
            secret,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_exp": True},
        )
    except JWTError as exc:
        raise ValueError(f"Invalid or expired report token: {exc}") from exc

    if payload.get("scope") != "report_view_only":
        raise ValueError("Invalid token scope: expected report_view_only")

    if not payload.get("project_id") or not payload.get("run_id"):
        raise ValueError("Malformed report token: missing project_id or run_id")

    return payload

