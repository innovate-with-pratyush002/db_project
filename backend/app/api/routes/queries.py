from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query as QueryParam, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.query_analyzer import analyze_queries, persist_query_telemetry
from app.api.deps import get_current_project, verify_project_access
from app.api.schemas.common import PaginatedResponse, PaginationParams
from app.api.schemas.queries import (
    IngestBatchRequest,
    QueryItemResponse,
)
from app.database.models import Project, Query, QueryExecution
from app.database.session import get_db

logger = logging.getLogger("app.api.routes.queries")
router = APIRouter(tags=["Queries"])


@router.get(
    "/projects/{project_id}/queries",
    response_model=PaginatedResponse[QueryItemResponse],
    summary="List Normalized Query Patterns & Execution Stats (Paginated)",
)
async def list_project_queries(
    project_id: str,
    search: str | None = QueryParam(default=None, description="Substring search within normalized_pattern"),
    min_avg_ms: float | None = QueryParam(default=None, ge=0, description="Minimum average execution time in ms"),
    pagination: PaginationParams = Depends(),
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[QueryItemResponse]:
    """Retrieve normalized query patterns for a project with aggregated execution statistics.

    Supports search filtering, execution time filtering, and limit/offset pagination.
    Strictly protected against IDOR (requires valid project access).
    """
    base_query = (
        select(
            Query.id,
            Query.project_id,
            Query.normalized_pattern,
            Query.raw_example,
            Query.first_seen,
            Query.last_seen,
            func.count(QueryExecution.id).label("execution_count"),
            func.coalesce(func.sum(QueryExecution.execution_time_ms), 0.0).label("total_execution_time_ms"),
            func.coalesce(func.avg(QueryExecution.execution_time_ms), 0.0).label("avg_execution_time_ms"),
            func.coalesce(func.min(QueryExecution.execution_time_ms), 0.0).label("min_execution_time_ms"),
            func.coalesce(func.max(QueryExecution.execution_time_ms), 0.0).label("max_execution_time_ms"),
        )
        .outerjoin(QueryExecution, Query.id == QueryExecution.query_id)
        .where(Query.project_id == project.id)
        .group_by(
            Query.id,
            Query.project_id,
            Query.normalized_pattern,
            Query.raw_example,
            Query.first_seen,
            Query.last_seen,
        )
    )

    if search:
        base_query = base_query.where(Query.normalized_pattern.ilike(f"%{search}%"))

    if min_avg_ms is not None:
        base_query = base_query.having(
            func.coalesce(func.avg(QueryExecution.execution_time_ms), 0.0) >= min_avg_ms
        )

    count_subquery = base_query.subquery()
    total = (await db.execute(select(func.count()).select_from(count_subquery))).scalar_one()

    paginated_query = (
        base_query.order_by(Query.last_seen.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    )
    rows = (await db.execute(paginated_query)).all()

    items = [
        QueryItemResponse(
            id=row.id,
            project_id=row.project_id,
            normalized_pattern=row.normalized_pattern,
            raw_example=row.raw_example,
            first_seen=row.first_seen,
            last_seen=row.last_seen,
            execution_count=row.execution_count,
            total_execution_time_ms=float(row.total_execution_time_ms),
            avg_execution_time_ms=round(float(row.avg_execution_time_ms), 2),
            min_execution_time_ms=round(float(row.min_execution_time_ms), 2),
            max_execution_time_ms=round(float(row.max_execution_time_ms), 2),
        )
        for row in rows
    ]

    return PaginatedResponse(
        items=items,
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.post(
    "/queries/ingest",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest Telemetry Batch from SDK",
)
async def ingest_queries(
    payload: IngestBatchRequest,
    project: Project = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Ingest a batch of queries captured and sanitized by the application SDK.

    Authenticated via project X-API-Key header. If analysis_run_id is provided,
    the queries are normalized, grouped, and persisted into the database.
    """
    logger.info(
        "Received query telemetry batch of %s queries for project %s",
        len(payload.queries),
        project.id,
    )

    if payload.analysis_run_id:
        summary = await analyze_queries(
            db=db,
            project_id=project.id,
            analysis_run_id=payload.analysis_run_id,
            captured_queries=payload.queries,
            auto_commit=True,
        )
        res = summary.to_dict()
        res["status"] = "analyzed"
        return res

    if payload.queries:
        await persist_query_telemetry(
            db=db,
            project_id=project.id,
            captured_queries=payload.queries,
            analysis_run_id=None,
            auto_commit=True,
        )

    return {
        "status": "accepted",
        "project_id": project.id,
        "queries_received": len(payload.queries),
    }
