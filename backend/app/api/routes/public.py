"""Public Unauthenticated Routes for Magic-Link Report Access."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query as QueryParam, Request, Response, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.schemas.analysis import PublicReportResponse
from app.api.schemas.findings import FindingDetailResponse
from app.core.security import limiter, verify_report_token
from app.database.models import AnalysisRun, Finding, analysis_run_findings
from app.database.session import get_db

logger = logging.getLogger("app.api.routes.public")
router = APIRouter(prefix="/public", tags=["Public Reports"])


@router.get(
    "/report/{run_id}",
    response_model=PublicReportResponse,
    summary="Get Public Analysis Report (Magic Link)",
)
@limiter.limit("60/hour")
async def get_public_report(
    request: Request,
    response: Response,
    run_id: str,
    token: str = QueryParam(..., description="Signed JWT magic-link token"),
    db: AsyncSession = Depends(get_db),
) -> PublicReportResponse:
    """Retrieve full findings and health-score report for an analysis run using a magic-link token.

    Unauthenticated endpoint: does not require a user login or API key.
    Enforces signature, expiration, run_id matching, and IP rate limiting (60/hour).
    """
    try:
        claims = verify_report_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired report token",
        )

    if claims.get("run_id") != run_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token does not grant access to this analysis run",
        )

    stmt = select(AnalysisRun).where(
        AnalysisRun.id == run_id,
        AnalysisRun.project_id == claims.get("project_id"),
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis run not found",
        )

    findings_stmt = (
        select(Finding)
        .options(
            selectinload(Finding.recommendations),
            selectinload(Finding.ai_explanations),
        )
        .where(
            or_(
                Finding.analysis_run_id == run.id,
                Finding.id.in_(
                    select(analysis_run_findings.c.finding_id).where(
                        analysis_run_findings.c.analysis_run_id == run.id
                    )
                ),
            )
        )
        .order_by(Finding.created_at.asc())
    )
    findings = list((await db.execute(findings_stmt)).scalars().all())

    high_count = 0
    medium_count = 0
    low_count = 0
    finding_details: list[FindingDetailResponse] = []

    for f in findings:
        sev_name = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
        if sev_name == "HIGH":
            high_count += 1
        elif sev_name == "MEDIUM":
            medium_count += 1
        elif sev_name == "LOW":
            low_count += 1

        exp_text = f.ai_explanations[0].explanation_text if f.ai_explanations else None
        rec_text = f.recommendations[0].recommendation_text if f.recommendations else None

        finding_details.append(
            FindingDetailResponse(
                id=f.id,
                analysis_run_id=run.id,
                type=f.type,
                severity=f.severity,
                file_path=f.file_path,
                line_number=f.line_number,
                details_json=f.details_json,
                created_at=f.created_at,
                recommendations=f.recommendations,
                ai_explanations=f.ai_explanations,
                explanation=exp_text,
                recommendation=rec_text,
            )
        )

    findings_count = len(findings)
    healthy_count = max(0, (run.total_queries_analyzed or 0) - findings_count)
    findings_summary = {
        "HIGH": high_count,
        "MEDIUM": medium_count,
        "LOW": low_count,
        "HEALTHY": healthy_count,
    }

    status_str = run.status.value if hasattr(run.status, "value") else str(run.status)
    return PublicReportResponse(
        run_id=run.id,
        project_id=run.project_id,
        status=status_str,
        health_score=run.health_score,
        total_queries_analyzed=run.total_queries_analyzed,
        started_at=run.started_at,
        completed_at=run.completed_at,
        findings_count=findings_count,
        findings_summary=findings_summary,
        findings=finding_details,
    )
