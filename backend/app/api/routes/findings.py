from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query as QueryParam
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import verify_finding_access, verify_run_access
from app.api.schemas.common import PaginatedResponse, PaginationParams
from app.api.schemas.findings import (
    FindingDetailResponse,
    FindingStatusUpdateRequest,
    FindingSummaryResponse,
)
from app.database.models import (
    AnalysisRun,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    analysis_run_findings,
)
from app.database.session import get_db

logger = logging.getLogger("app.api.routes.findings")
router = APIRouter(tags=["Findings"])


@router.get(
    "/analysis-runs/{run_id}/findings",
    response_model=PaginatedResponse[FindingSummaryResponse],
    summary="List Findings for Analysis Run (Filtered & Paginated)",
)
async def list_analysis_run_findings(
    run_id: str,
    severity: FindingSeverity | None = QueryParam(default=None, description="Filter by finding severity"),
    type: FindingType | None = QueryParam(default=None, description="Filter by anti-pattern type"),
    pagination: PaginationParams = Depends(),
    run_access: tuple[AnalysisRun, Project] = Depends(verify_run_access),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[FindingSummaryResponse]:
    """Retrieve findings for an analysis run with optional severity/type filtering and pagination.

    Strictly protected against IDOR (requires valid run/project access).
    """
    run, project = run_access

    run_condition = or_(
        Finding.analysis_run_id == run.id,
        Finding.id.in_(
            select(analysis_run_findings.c.finding_id).where(
                analysis_run_findings.c.analysis_run_id == run.id
            )
        ),
    )
    stmt = select(Finding).where(run_condition)
    count_stmt = select(func.count(Finding.id)).where(run_condition)

    if severity is not None:
        stmt = stmt.where(Finding.severity == severity)
        count_stmt = count_stmt.where(Finding.severity == severity)

    if type is not None:
        stmt = stmt.where(Finding.type == type)
        count_stmt = count_stmt.where(Finding.type == type)

    total = (await db.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(Finding.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    findings = list((await db.execute(stmt)).scalars().all())

    return PaginatedResponse(
        items=findings,
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/findings/{finding_id}",
    response_model=FindingDetailResponse,
    summary="Get Detailed Finding with Recommendations & AI Explanation",
)
async def get_finding_detail(
    finding_id: str,
    finding_access: tuple[Finding, AnalysisRun, Project] = Depends(verify_finding_access),
    db: AsyncSession = Depends(get_db),
) -> FindingDetailResponse:
    """Retrieve full finding details, including structured evidence, recommendations, and AI explanation.

    Strictly protected against IDOR (caller must have access to the parent project).
    """
    finding, run, project = finding_access

    stmt = (
        select(Finding)
        .options(
            selectinload(Finding.recommendations),
            selectinload(Finding.ai_explanations),
        )
        .where(Finding.id == finding.id)
    )
    detailed_finding = (await db.execute(stmt)).scalar_one()

    exp_text = None
    if detailed_finding.ai_explanations:
        exp_text = detailed_finding.ai_explanations[0].explanation_text

    rec_text = None
    if detailed_finding.recommendations:
        rec_text = detailed_finding.recommendations[0].recommendation_text

    return FindingDetailResponse(
        id=detailed_finding.id,
        analysis_run_id=detailed_finding.analysis_run_id,
        type=detailed_finding.type,
        severity=detailed_finding.severity,
        file_path=detailed_finding.file_path,
        line_number=detailed_finding.line_number,
        details_json=detailed_finding.details_json,
        created_at=detailed_finding.created_at,
        recommendations=detailed_finding.recommendations,
        ai_explanations=detailed_finding.ai_explanations,
        explanation=exp_text,
        recommendation=rec_text,
    )


@router.patch(
    "/findings/{finding_id}",
    response_model=FindingDetailResponse,
    summary="Update Finding Status (e.g. Mark as Resolved)",
)
async def update_finding_status(
    finding_id: str,
    payload: FindingStatusUpdateRequest,
    finding_access: tuple[Finding, AnalysisRun, Project] = Depends(verify_finding_access),
    db: AsyncSession = Depends(get_db),
) -> FindingDetailResponse:
    """Update status of finding in details_json (IDOR protected)."""
    finding, run, project = finding_access
    curr_details = dict(finding.details_json or {})
    curr_details["status"] = payload.status
    finding.details_json = curr_details
    await db.commit()
    await db.refresh(finding)
    return await get_finding_detail(finding_id=finding.id, finding_access=finding_access, db=db)

