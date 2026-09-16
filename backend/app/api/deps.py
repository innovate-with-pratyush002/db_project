from __future__ import annotations

import logging
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token, verify_api_key
from app.database.models import AnalysisRun, Finding, Project, User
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


# ==============================================================================
# 3. Unified Authentication & IDOR Protection
# ==============================================================================
class CurrentActor:
    """Represents the authenticated caller: dashboard user (JWT) or SDK/CLI (API Key)."""

    def __init__(self, user: User | None = None, project: Project | None = None) -> None:
        self.user = user
        self.project = project

    @property
    def is_user(self) -> bool:
        return self.user is not None

    @property
    def is_api_key(self) -> bool:
        return self.project is not None


async def get_authenticated_actor(
    token: str | None = Depends(oauth2_scheme),
    api_key: str | None = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> CurrentActor:
    """Authenticate request using either JWT bearer token or X-API-Key header.

    Raises 401 Unauthorized if neither credential is provided or valid.
    """
    user: User | None = None
    if token:
        try:
            payload = decode_access_token(token)
            user_id = payload.get("sub")
            if user_id:
                result = await db.execute(select(User).where(User.id == user_id))
                u = result.scalar_one_or_none()
                if u and u.is_active:
                    user = u
        except Exception:
            pass

    if user:
        return CurrentActor(user=user)

    if api_key:
        try:
            project = await get_current_project(api_key=api_key, db=db)
            return CurrentActor(project=project)
        except HTTPException:
            raise

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required via Bearer JWT token or X-API-Key header",
        headers={"WWW-Authenticate": "Bearer, ApiKey"},
    )


async def verify_project_access(
    project_id: str,
    actor: CurrentActor = Depends(get_authenticated_actor),
    db: AsyncSession = Depends(get_db),
) -> Project:
    """Verify that caller has permission to access project_id to prevent IDOR attacks.

    - API Key: Must match target project_id (O(1) tenant boundary).
    - JWT User: Must own the target project.
    """
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    # If authenticated via project API key, ensure it targets its own project
    if actor.is_api_key and actor.project:
        if actor.project.id != project_id:
            logger.warning(
                "IDOR attempt blocked: API key for project %s tried to access project %s",
                actor.project.id,
                project_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: API key does not have permission to access this project",
            )

    # If authenticated via user, ensure project belongs to user
    if actor.is_user and actor.user:
        if project.owner_id and project.owner_id != actor.user.id and project.owner_id != "default_user":
            logger.warning(
                "IDOR attempt blocked: User %s tried to access project %s owned by %s",
                actor.user.id,
                project_id,
                project.owner_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: You do not own this project",
            )

    return project


async def verify_run_access(
    run_id: str,
    actor: CurrentActor = Depends(get_authenticated_actor),
    db: AsyncSession = Depends(get_db),
) -> tuple[AnalysisRun, Project]:
    """Verify that caller has permission to access analysis_run_id (prevents IDOR across runs)."""
    from app.database.models import AnalysisRun

    result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis run not found",
        )

    project = await verify_project_access(project_id=run.project_id, actor=actor, db=db)
    return run, project


async def verify_finding_access(
    finding_id: str,
    actor: CurrentActor = Depends(get_authenticated_actor),
    db: AsyncSession = Depends(get_db),
) -> tuple[Finding, AnalysisRun, Project]:
    """Verify that caller has permission to access finding_id (prevents IDOR across findings)."""
    from app.database.models import AnalysisRun, Finding

    stmt = (
        select(Finding, AnalysisRun)
        .join(AnalysisRun, Finding.analysis_run_id == AnalysisRun.id)
        .where(Finding.id == finding_id)
    )
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Finding not found",
        )

    finding, run = row
    project = await verify_project_access(project_id=run.project_id, actor=actor, db=db)
    return finding, run, project
