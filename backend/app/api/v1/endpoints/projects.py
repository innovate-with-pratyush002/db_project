"""Project Management Endpoints.

Handles project creation, high-entropy API key generation, and key verification.
"""

import logging
import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_project
from app.api.schemas.project import (
    ProjectCreateRequest,
    ProjectCreateResponse,
    ProjectResponse,
)
from app.core.security import hash_api_key
from app.database.models import Project
from app.database.session import get_db

logger = logging.getLogger("app.api.v1.projects")
router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post(
    "",
    response_model=ProjectCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Project & Generate One-Time API Key"
)
async def create_project(
    payload: ProjectCreateRequest,
    db: AsyncSession = Depends(get_db)
) -> ProjectCreateResponse:
    """Create a new project and generate its project API key.

    CRITICAL SECURITY GUARANTEE:
    The generated raw API key is returned in the response payload ONCE.
    Only its cryptographically secure bcrypt hash is stored in the database.
    """
    project_id = str(uuid.uuid4())

    # Generate high-entropy API key: dba_<project_id>_<32_random_urlsafe_bytes>
    raw_token = secrets.token_urlsafe(32)
    raw_api_key = f"dba_{project_id}_{raw_token}"
    hashed_key = hash_api_key(raw_api_key)

    # Convert connection config model to dictionary for encrypted storage if provided
    conn_dict = None
    if payload.postgres_connection_config:
        conn_dict = payload.postgres_connection_config.model_dump()

    project = Project(
        id=project_id,
        name=payload.name,
        description=payload.description,
        postgres_connection_config=conn_dict,
        api_key_hash=hashed_key,
        owner_id="default_user",
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    logger.info(f"Created project {project.name} (id={project.id}) with hashed API key")

    return ProjectCreateResponse(
        id=project.id,
        name=project.name,
        description=project.description,
        api_key=raw_api_key, # Returned ONLY ONCE
        created_at=project.created_at,
    )


@router.get(
    "",
    response_model=list[ProjectResponse],
    summary="List Projects"
)
async def list_projects(db: AsyncSession = Depends(get_db)) -> list[Project]:
    """Return all projects. Never exposes API keys or hashes."""
    result = await db.execute(select(Project).order_by(Project.created_at.desc()))
    return list(result.scalars().all())


@router.get(
    "/verify-auth",
    summary="Verify CLI API Key Authentication"
)
async def verify_project_api_key(
    project: Project = Depends(get_current_project)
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
    summary="Get Project Details"
)
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db)
) -> Project:
    """Retrieve details for a single project by ID."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    return project
