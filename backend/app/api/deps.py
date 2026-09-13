"""FastAPI Security & Authentication Dependencies.

Provides dependency injection functions for:
1. get_current_user: Authenticates dashboard users via JWT Bearer tokens.
2. get_current_project: Authenticates CLI/SDK queries via X-API-Key header.
"""

import logging
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token, verify_api_key
from app.database.models import Project, User
from app.database.session import get_db

logger = logging.getLogger("app.api.deps")

# Security Schemes
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login",
    auto_error=False
)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


# ==============================================================================
# 1. Dashboard User Authentication (JWT)
# ==============================================================================
async def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate Bearer JWT access token and return active authenticated user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise credentials_exception

    try:
        payload = decode_access_token(token)
        user_id: str | None = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError as exc:
        logger.warning(f"JWT access token validation failed: {exc}")
        raise credentials_exception from exc

    # Retrieve user from database
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        logger.warning(f"User {user_id} referenced in valid token not found in database")
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )

    return user


# ==============================================================================
# 2. Project / CLI Authentication (X-API-Key)
# ==============================================================================
async def get_current_project(
    api_key: str | None = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Project:
    """Validate project API key from X-API-Key header and return associated Project.

    Supports structured keys (`dba_{project_id}_{secret}`) for instant O(1)
    indexed lookup, with fallback lookup for arbitrary key tokens.
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header for project authentication",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    matched_project: Project | None = None

    # Check for structured key format: dba_{project_id}_{secret}
    parts = api_key.split("_")
    if len(parts) >= 3 and parts[0] == "dba":
        candidate_project_id = parts[1]
        result = await db.execute(
            select(Project).where(Project.id == candidate_project_id)
        )
        project = result.scalar_one_or_none()
        if project and project.api_key_hash:
            if verify_api_key(api_key, project.api_key_hash):
                matched_project = project

    # Fallback lookup across projects if key is not prefixed with project_id
    if not matched_project:
        result = await db.execute(
            select(Project).where(Project.api_key_hash.is_not(None))
        )
        projects = result.scalars().all()
        for project in projects:
            if project.api_key_hash and verify_api_key(api_key, project.api_key_hash):
                matched_project = project
                break

    if not matched_project:
        logger.warning("Failed API key authentication attempt")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    return matched_project
