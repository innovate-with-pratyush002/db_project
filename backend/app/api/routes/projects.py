from datetime import datetime, timezone
import logging
import re
import secrets
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, Security, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentActor,
    get_authenticated_actor,
    get_current_project,
    oauth2_scheme,
    api_key_header,
    verify_project_access,
)
from app.api.schemas.common import PaginatedResponse, PaginationParams
from app.api.schemas.project import (
    ProjectCreateRequest,
    ProjectCreateResponse,
    ProjectRegisterRequest,
    ProjectRegisterResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from app.core.security import hash_api_key, limiter
from app.database.models import Project
from app.database.session import get_db

logger = logging.getLogger("app.api.routes.projects")
router = APIRouter(prefix="/projects", tags=["Projects"])


def validate_project_name(raw_name: str) -> str:
    """Validate project name against empty, too long, or suspicious characters."""
    cleaned = raw_name.strip() if raw_name else ""
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project name cannot be empty.",
        )
    if len(cleaned) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project name cannot exceed 100 characters.",
        )
    if ".." in cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project name cannot contain directory traversal patterns.",
        )
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9 _\.-]{0,99}$", cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project name contains invalid or suspicious characters. Allowed: alphanumeric, spaces, hyphens, underscores, dots.",
        )
    return cleaned


@router.post(
    "/register",
    response_model=ProjectRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Project from CLI (Unauthenticated Bootstrap)",
)
@limiter.limit("10/hour")
async def register_project_cli(
    request: Request,
    response: Response,
    payload: ProjectRegisterRequest,
    x_client_fingerprint: str | None = Header(default=None, alias="X-Client-Fingerprint"),
    db: AsyncSession = Depends(get_db),
) -> ProjectRegisterResponse:
    """Unauthenticated write endpoint for CLI project initialization (db-analyzer init).

    Guarantees:
    1. Zero pre-existing auth required.
    2. Strict SlowAPI rate limiting (10 requests/hour per client IP).
    3. Input validation against empty, long, or suspicious names.
    4. Optional fingerprint header validated if present.
    5. API key generated, stored ONLY as bcrypt hash, and returned ONCE.
    6. Audit log records project_id, timestamp, and source IP (never the API key).
    """
    # 1. Anti-abuse validation
    sanitized_name = validate_project_name(payload.name)

    if x_client_fingerprint is not None:
        cleaned_fp = x_client_fingerprint.strip()
        if cleaned_fp and not re.match(r"^[a-zA-Z0-9_\-]{4,64}$", cleaned_fp):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid client fingerprint format.",
            )

    # 2. Cryptographic key generation
    project_id = str(uuid.uuid4())
    raw_token = secrets.token_urlsafe(32)
    raw_api_key = f"dba_{project_id}_{raw_token}"
    hashed_key = hash_api_key(raw_api_key)

    # 3. Create project row
    project = Project(
        id=project_id,
        name=sanitized_name,
        description=payload.description or "Initialized via CLI",
        api_key_hash=hashed_key,
        owner_id="default_user",
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    # 4. Audit logging (source IP, timestamp, project_id — NEVER API key)
    client_ip = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for")
    source_ip = forwarded_for.split(",")[0].strip() if forwarded_for else client_ip
    timestamp = datetime.now(timezone.utc).isoformat()

    logger.info(
        "CLI project registration audit: project_id=%s, timestamp=%s, source_ip=%s, project_name=%s",
        project.id,
        timestamp,
        source_ip,
        project.name,
    )

    return ProjectRegisterResponse(
        project_id=project.id,
        api_key=raw_api_key,
        id=project.id,
        name=project.name,
    )


async def get_optional_actor(
    token: str | None = Depends(oauth2_scheme),
    api_key: str | None = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> CurrentActor | None:
    """Resolve authenticated actor if credentials present, otherwise return None."""
    try:
        return await get_authenticated_actor(token=token, api_key=api_key, db=db)
    except HTTPException:
        return None


@router.post(
    "",
    response_model=ProjectCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Project & Generate One-Time API Key",
)
async def create_project(
    payload: ProjectCreateRequest,
    actor: CurrentActor | None = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProjectCreateResponse:
    """Create a new project and generate its high-entropy API key.

    CRITICAL SECURITY GUARANTEE:
    The generated raw API key is returned in the response payload ONCE.
    Only its cryptographically secure bcrypt hash is stored in the database.
    """
    project_id = str(uuid.uuid4())

    raw_token = secrets.token_urlsafe(32)
    raw_api_key = f"dba_{project_id}_{raw_token}"
    hashed_key = hash_api_key(raw_api_key)

    conn_dict = None
    if payload.postgres_connection_config:
        conn_dict = payload.postgres_connection_config.model_dump()

    owner_id = "default_user"
    if actor and actor.is_user and actor.user:
        owner_id = actor.user.id

    project = Project(
        id=project_id,
        name=payload.name,
        description=payload.description,
        postgres_connection_config=conn_dict,
        api_key_hash=hashed_key,
        owner_id=owner_id,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    logger.info("Created project %s (id=%s) with hashed API key", project.name, project.id)

    return ProjectCreateResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        api_key=raw_api_key,
        created_at=project.created_at,
    )


@router.get(
    "",
    response_model=PaginatedResponse[ProjectResponse],
    summary="List Projects (Paginated)",
)
async def list_projects(
    pagination: PaginationParams = Depends(),
    actor: CurrentActor = Depends(get_authenticated_actor),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[ProjectResponse]:
    """Return projects accessible to the authenticated actor with limit/offset pagination.

    - API Key: Returns only its own project.
    - JWT User: Returns projects owned by this user.
    """
    if actor.is_api_key and actor.project:
        query = select(Project).where(Project.id == actor.project.id)
        count_query = select(func.count(Project.id)).where(Project.id == actor.project.id)
    else:
        user_id = actor.user.id if (actor.user and actor.user.id) else "default_user"
        filter_clause = or_(Project.owner_id == user_id, Project.owner_id == "default_user")
        query = select(Project).where(filter_clause)
        count_query = select(func.count(Project.id)).where(filter_clause)

    total = (await db.execute(count_query)).scalar_one()

    query = query.order_by(Project.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    items = list((await db.execute(query)).scalars().all())

    return PaginatedResponse(
        items=items,
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/verify-auth",
    summary="Verify CLI API Key Authentication",
)
async def verify_project_api_key(
    project: Project = Depends(get_current_project),
) -> dict[str, str]:
    """Test endpoint for CLI tools (db-analyzer init / start) to verify API key validity."""
    return {
        "status": "authenticated",
        "project_id": project.id,
        "project_name": project.name,
    }


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get Project Details",
)
async def get_project(
    project_id: str,
    project: Project = Depends(verify_project_access),
) -> Project:
    """Retrieve details for a single project by ID (IDOR protected)."""
    return project


@router.put(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Update Project Details",
)
async def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> Project:
    """Update project name, description, or target database connection config (IDOR protected)."""
    if payload.name is not None:
        project.name = payload.name
    if payload.description is not None:
        project.description = payload.description
    if payload.postgres_connection_config is not None:
        project.postgres_connection_config = payload.postgres_connection_config.model_dump()

    await db.commit()
    await db.refresh(project)
    logger.info("Updated project %s (id=%s)", project.name, project.id)
    return project


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Project",
)
async def delete_project(
    project_id: str,
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Delete a project and all cascading child data (IDOR protected)."""
    await db.delete(project)
    await db.commit()
    logger.info("Deleted project %s (id=%s)", project.name, project.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{project_id}/regenerate-key",
    response_model=ProjectCreateResponse,
    summary="Regenerate Project API Key",
)
@limiter.limit("5/minute")
async def regenerate_project_api_key(
    request: Request,
    response: Response,
    project_id: str,
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> ProjectCreateResponse:
    """Regenerate the project API key. Invalidates the old key and returns the new raw key ONCE."""
    raw_token = secrets.token_urlsafe(32)
    raw_api_key = f"dba_{project.id}_{raw_token}"
    project.api_key_hash = hash_api_key(raw_api_key)

    await db.commit()
    await db.refresh(project)
    logger.info("Regenerated API key for project %s (id=%s)", project.name, project.id)

    return ProjectCreateResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        api_key=raw_api_key,
        created_at=project.created_at,
    )

