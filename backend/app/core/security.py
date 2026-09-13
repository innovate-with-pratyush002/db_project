"""Security Utilities: API Key Hashing, JWT Tokens, and Rate Limiting.

Provides robust cryptography helpers for:
1. CLI-to-backend authentication via bcrypt-hashed API keys.
2. Dashboard-to-backend authentication via signed JWT access tokens.
3. SlowAPI rate-limiting initialization.
"""

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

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
    hashed_bytes = bcrypt.hashpw(api_key.encode("utf-8"), salt)
    return hashed_bytes.decode("utf-8")


def verify_api_key(plain_api_key: str, hashed_api_key: str) -> bool:
    """Verify a plain API key against its bcrypt hash in constant time."""
    try:
        return bcrypt.checkpw(
            plain_api_key.encode("utf-8"),
            hashed_api_key.encode("utf-8")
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
    """Create a signed JWT access token."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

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
        JWTError: If token signature is invalid or token is expired.
    """
    secret = settings.JWT_SECRET or "dev_fallback_secret_key"
    payload = jwt.decode(
        token,
        secret,
        algorithms=[settings.JWT_ALGORITHM],
        options={"verify_exp": True, "verify_sub": True}
    )
    return payload
