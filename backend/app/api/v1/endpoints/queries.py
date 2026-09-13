"""Query Ingestion API Endpoint for db-analyzer SDK."""

import logging
from typing import Any
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import get_current_project
from app.database.models import Project

logger = logging.getLogger("app.api.v1.queries")
router = APIRouter(prefix="/queries", tags=["Queries"])


class IngestQueryItem(BaseModel):
    raw_sql: str = Field(min_length=1, description="Raw captured SQL statement")
    parameters: Any = Field(default=None, description="Sanitized parameter values")
    execution_time_ms: float = Field(ge=0, description="Query execution duration in milliseconds")
    call_location_file: str | None = Field(default=None, description="Calling application source file")
    call_location_line: int | None = Field(default=None, description="Calling line number")
    transaction_id: str | None = Field(default=None, description="Transaction correlation identifier")
    timestamp: float | None = Field(default=None, description="Unix timestamp of query execution")

    model_config = ConfigDict(extra="forbid")


class IngestBatchRequest(BaseModel):
    queries: list[IngestQueryItem] = Field(min_length=1, description="Batch of captured queries")

    model_config = ConfigDict(extra="forbid")


@router.post(
    "/ingest",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest Telemetry Batch from SDK"
)
async def ingest_queries(
    payload: IngestBatchRequest,
    project: Project = Depends(get_current_project),
) -> dict[str, Any]:
    """Ingest a batch of queries captured and sanitized by the application SDK.

    Authenticated via project X-API-Key header.
    """
    logger.info(
        f"Received query telemetry batch of {len(payload.queries)} queries for project {project.id}"
    )
    return {
        "status": "accepted",
        "project_id": project.id,
        "queries_received": len(payload.queries),
    }
