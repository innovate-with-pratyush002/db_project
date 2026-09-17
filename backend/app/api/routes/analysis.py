import logging
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import verify_project_access, verify_run_access
from app.api.schemas.analysis import (
    AnalysisRunResponse,
    AnalysisRunSummaryResponse,
    AnalysisTriggerResponse,
)
from app.api.schemas.common import PaginatedResponse, PaginationParams
from app.core.config import settings
from app.core.security import generate_report_token, limiter
from app.database.models import AnalysisRun, AnalysisStatus, Finding, Project
from app.database.session import get_db
from app.services.analysis_service import run_analysis_pipeline_background

logger = logging.getLogger("app.api.routes.analysis")
router = APIRouter(tags=["Analysis"])


@router.post(
    "/projects/{project_id}/analyze",
    response_model=AnalysisTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger Project Analysis Run (Background Task)",
)
@limiter.limit("10/minute")
async def trigger_project_analysis(
    request: Request,
    response: Response,
    project_id: str,
    background_tasks: BackgroundTasks,
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> AnalysisTriggerResponse:
    """Trigger the full analysis pipeline asynchronously via FastAPI BackgroundTasks.

    Returns immediately with an analysis_run_id (status: PENDING) so the client
    or CLI request does not time out on long analyses.
    Strictly protected against IDOR (requires valid project access).
    """
    run_id = str(uuid.uuid4())
    run = AnalysisRun(
        id=run_id,
        project_id=project.id,
        status=AnalysisStatus.PENDING,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    session_factory = getattr(request.app.state, "session_factory", None)
    if not session_factory and hasattr(db, "bind") and db.bind:
        session_factory = async_sessionmaker(
            bind=db.bind,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    background_tasks.add_task(
        run_analysis_pipeline_background,
        analysis_run_id=run.id,
        session_factory=session_factory,
    )
    logger.info("Enqueued analysis run %s for project %s in background", run.id, project.id)

    status_str = run.status.value if hasattr(run.status, "value") else str(run.status)
    return AnalysisTriggerResponse(
        analysis_run_id=run.id,
        id=run.id,
        project_id=project.id,
        status=status_str,
        message="Analysis pipeline queued in background",
    )


@router.get(
    "/projects/{project_id}/analysis-runs",
    response_model=PaginatedResponse[AnalysisRunSummaryResponse],
    summary="List Analysis Runs for Project (Paginated)",
)
async def list_project_analysis_runs(
    project_id: str,
    pagination: PaginationParams = Depends(),
    project: Project = Depends(verify_project_access),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AnalysisRunSummaryResponse]:
    """List historical analysis runs for a project with limit/offset pagination (IDOR protected)."""
    count_stmt = select(func.count(AnalysisRun.id)).where(AnalysisRun.project_id == project.id)
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(AnalysisRun)
        .where(AnalysisRun.project_id == project.id)
        .order_by(AnalysisRun.started_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    )
    runs = list((await db.execute(stmt)).scalars().all())

    items = [
        AnalysisRunSummaryResponse(
            id=r.id,
            project_id=r.project_id,
            status=r.status.value if hasattr(r.status, "value") else str(r.status),
            health_score=r.health_score,
            total_queries_analyzed=r.total_queries_analyzed,
            started_at=r.started_at,
            completed_at=r.completed_at,
        )
        for r in runs
    ]

    return PaginatedResponse(
        items=items,
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/analysis-runs/{run_id}",
    response_model=AnalysisRunResponse,
    summary="Get Analysis Run Status & Health Score",
)
async def get_analysis_run(
    run_id: str,
    run_access: tuple[AnalysisRun, Project] = Depends(verify_run_access),
    db: AsyncSession = Depends(get_db),
) -> AnalysisRunResponse:
    """Retrieve status, health score, query volume, and findings count for an analysis run (IDOR protected)."""
    run, project = run_access

    findings_stmt = (
        select(Finding.severity, func.count(Finding.id))
        .where(Finding.analysis_run_id == run.id)
        .group_by(Finding.severity)
    )
    severity_counts = dict((await db.execute(findings_stmt)).all())
    high_count = 0
    medium_count = 0
    low_count = 0
    for sev, count in severity_counts.items():
        sev_name = sev.value if hasattr(sev, "value") else str(sev)
        if sev_name == "HIGH":
            high_count = count
        elif sev_name == "MEDIUM":
            medium_count = count
        elif sev_name == "LOW":
            low_count = count

    findings_count = high_count + medium_count + low_count
    healthy_count = max(0, (run.total_queries_analyzed or 0) - findings_count)
    findings_summary = {
        "HIGH": high_count,
        "MEDIUM": medium_count,
        "LOW": low_count,
        "HEALTHY": healthy_count,
    }

    report_url = run.report_url
    if not report_url and run.status == AnalysisStatus.COMPLETED:
        token = generate_report_token(project.id, run.id)
        base_url = settings.DASHBOARD_BASE_URL.rstrip("/")
        report_url = f"{base_url}/report/{run.id}?token={token}"
        run.report_url = report_url
        await db.commit()

    status_str = run.status.value if hasattr(run.status, "value") else str(run.status)
    return AnalysisRunResponse(
        id=run.id,
        project_id=run.project_id,
        status=status_str,
        health_score=run.health_score,
        total_queries_analyzed=run.total_queries_analyzed,
        started_at=run.started_at,
        completed_at=run.completed_at,
        findings_count=findings_count,
        dashboard_url=report_url,
        report_url=report_url,
        findings_summary=findings_summary,
    )


@router.get(
    "/projects/{project_id}/runs/{run_id}",
    response_model=AnalysisRunResponse,
    summary="Get Analysis Run Status (Project-Scoped Alias)",
    include_in_schema=False,
)
async def get_project_analysis_run_alias(
    project_id: str,
    run_id: str,
    run_access: tuple[AnalysisRun, Project] = Depends(verify_run_access),
    db: AsyncSession = Depends(get_db),
) -> AnalysisRunResponse:
    """Backward-compatible alias for /analysis-runs/{run_id} scoped under /projects/{project_id}."""
    run, project = run_access
    if run.project_id != project_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis run not found for this project",
        )
    return await get_analysis_run(run_id=run_id, run_access=run_access, db=db)
