"""Analysis Orchestration Service.

Orchestrates all deterministic detectors (N+1, Missing Index, Sequential Scan,
Expensive Join, Repeated Query, Excessive Fetch, Long Transaction, Deadlock Risk)
for a given analysis run. Enforces finding deduplication, calculates health scores,
updates analysis run states, and supports asynchronous background execution.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analyzer.transaction_analyzer import analyze_and_persist_transactions
from app.core.config import settings
from app.core.security import generate_report_token
from app.database.models import (
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Query,
    QueryExecution,
    analysis_run_findings,
)
from app.database.session import async_session_factory
from app.detectors.excessive_fetch import detect_and_persist_excessive_fetch
from app.detectors.expensive_join import detect_and_persist_expensive_joins
from app.detectors.index_detector import detect_and_persist_missing_indexes
from app.detectors.lock_risk import detect_and_persist_deadlock_risks
from app.detectors.n_plus_one import detect_and_persist_n_plus_one
from app.detectors.repeated_query import detect_and_persist_repeated_queries
from app.detectors.sequential_scan import detect_and_persist_sequential_scans

logger = logging.getLogger("app.services.analysis_service")


# ==============================================================================
# 1. Health Score Calculation
# ==============================================================================
def calculate_health_score(
    findings: Sequence[Finding],
    base_score: float | None = None,
    penalty_high: float | None = None,
    penalty_medium: float | None = None,
    penalty_low: float | None = None,
) -> float:
    """Calculate a database health score (0-100) based on finding severity counts.

    Formula:
      Score = max(0.0, Base - (N_HIGH * P_HIGH + N_MEDIUM * P_MED + N_LOW * P_LOW))
    Default formula (configurable via settings):
      Base: 100, HIGH: -8 points, MEDIUM: -4 points, LOW: -1 point.
    """
    base = float(base_score if base_score is not None else settings.HEALTH_SCORE_BASE)
    p_high = float(penalty_high if penalty_high is not None else settings.HEALTH_SCORE_PENALTY_HIGH)
    p_med = float(penalty_medium if penalty_medium is not None else settings.HEALTH_SCORE_PENALTY_MEDIUM)
    p_low = float(penalty_low if penalty_low is not None else settings.HEALTH_SCORE_PENALTY_LOW)

    high_count = sum(1 for f in findings if f.severity == FindingSeverity.HIGH)
    med_count = sum(1 for f in findings if f.severity == FindingSeverity.MEDIUM)
    low_count = sum(1 for f in findings if f.severity == FindingSeverity.LOW)

    total_penalty = (high_count * p_high) + (med_count * p_med) + (low_count * p_low)
    return max(0.0, round(base - total_penalty, 2))


# ==============================================================================
# 2. Finding Deduplication Helper
# ==============================================================================
def compute_finding_fingerprint(finding: Finding) -> tuple[str, str, int | str]:
    """Compute unique issue fingerprint based on type and call location or pattern."""
    f_type = finding.type.value if hasattr(finding.type, "value") else str(finding.type)

    if finding.file_path and finding.line_number is not None:
        return (f_type, finding.file_path, finding.line_number)

    # Fallback to normalized pattern or query in details_json if file/line not recorded
    details = finding.details_json or {}
    pattern = (
        details.get("normalized_pattern")
        or details.get("raw_example")
        or details.get("query")
        or details.get("table_name")
        or ""
    )
    return (f_type, "pattern", pattern)


# ==============================================================================
# 3. Main Analysis Orchestration Pipeline
# ==============================================================================
async def run_analysis_pipeline(
    analysis_run_id: str,
    db: AsyncSession,
    check_prior_open_findings: bool = True,
) -> AnalysisRun:
    """Orchestrate all detectors, deduplicate findings, compute health score, and update run status.

    Args:
        analysis_run_id: Unique identifier of the target analysis run.
        db: Active SQLAlchemy AsyncSession.
        check_prior_open_findings: If True, avoids recreating duplicate findings already open in the project.

    Returns:
        The updated AnalysisRun model instance.
    """
    # 1. Fetch AnalysisRun and Project
    stmt_run = select(AnalysisRun).where(AnalysisRun.id == analysis_run_id)
    run = (await db.execute(stmt_run)).scalar_one_or_none()
    if not run:
        raise ValueError(f"AnalysisRun with id '{analysis_run_id}' not found.")

    stmt_project = select(Project).where(Project.id == run.project_id)
    project = (await db.execute(stmt_project)).scalar_one_or_none()
    if not project:
        raise ValueError(f"Project with id '{run.project_id}' not found.")

    # 2. Mark run as RUNNING
    run.status = AnalysisStatus.RUNNING
    await db.commit()

    try:
        # 2.5 Link unassigned query executions captured for this project to this analysis run
        unassigned_stmt = (
            select(QueryExecution)
            .join(Query, QueryExecution.query_id == Query.id)
            .where(
                Query.project_id == run.project_id,
                QueryExecution.analysis_run_id.is_(None),
            )
        )
        unassigned_executions = list((await db.execute(unassigned_stmt)).scalars().all())
        for qe in unassigned_executions:
            qe.analysis_run_id = analysis_run_id
        if unassigned_executions:
            await db.flush()
            logger.info(
                "Linked %d previously unassigned query executions to analysis run %s",
                len(unassigned_executions),
                analysis_run_id,
            )

        # 3. Count executions analyzed in this run
        count_stmt = select(QueryExecution).where(QueryExecution.analysis_run_id == analysis_run_id)
        executions = (await db.execute(count_stmt)).scalars().all()
        run.total_queries_analyzed = len(executions)

        # 4. Run Telemetry-Based Detectors (Steps 9, 11, 12)
        logger.info("Executing telemetry detectors for run %s...", analysis_run_id)

        # N+1 Detector
        await detect_and_persist_n_plus_one(db=db, analysis_run_id=analysis_run_id, auto_commit=False)

        # Repeated Query Detector
        await detect_and_persist_repeated_queries(db=db, analysis_run_id=analysis_run_id, auto_commit=False)

        # Excessive Fetch Detector (AST SELECT * inspection on distinct queries)
        q_fetch_stmt = (
            select(Query)
            .join(QueryExecution, QueryExecution.query_id == Query.id)
            .where(QueryExecution.analysis_run_id == analysis_run_id)
            .distinct()
        )
        unique_run_queries = (await db.execute(q_fetch_stmt)).scalars().all()
        for uq in unique_run_queries:
            sql_text = uq.raw_example or uq.normalized_pattern
            if sql_text:
                await detect_and_persist_excessive_fetch(
                    db=db,
                    analysis_run_id=analysis_run_id,
                    query=sql_text,
                    auto_commit=False,
                )

        # Long Transaction Analyzer
        await analyze_and_persist_transactions(db=db, analysis_run_id=analysis_run_id, auto_commit=False)

        # Deadlock Risk Detector
        await detect_and_persist_deadlock_risks(db=db, analysis_run_id=analysis_run_id, auto_commit=False)

        # 5. Run Execution Plan-Based Detectors if target DB connection is available
        if project.postgres_connection_config:
            try:
                logger.info("Connecting to target database for execution plan analysis...")
                # Optional target DB EXPLAIN analysis for unique queries
                import asyncpg
                from app.analyzer.plan_analyzer import explain_query_connection

                conn_params = project.postgres_connection_config
                async with asyncpg.create_pool(**conn_params, min_size=1, max_size=2) as pool:
                    async with pool.acquire() as conn:
                        q_stmt = (
                            select(Query)
                            .join(QueryExecution, QueryExecution.query_id == Query.id)
                            .where(QueryExecution.analysis_run_id == analysis_run_id)
                            .distinct()
                        )
                        unique_queries = (await db.execute(q_stmt)).scalars().all()

                        for q in unique_queries:
                            sql = q.raw_example or q.normalized_pattern
                            if not sql:
                                continue
                            try:
                                plan = await explain_query_connection(conn=conn, sql=sql, allow_analyze=False)
                                await detect_and_persist_sequential_scans(
                                    db=db, analysis_run_id=analysis_run_id, plan_result=plan, auto_commit=False
                                )
                                await detect_and_persist_expensive_joins(
                                    db=db, analysis_run_id=analysis_run_id, plan_result=plan, auto_commit=False
                                )
                                await detect_and_persist_missing_indexes(
                                    db=db, analysis_run_id=analysis_run_id, plan_result=plan, conn=conn, auto_commit=False
                                )
                            except Exception as plan_err:
                                logger.debug("Plan analysis skipped for query %s: %s", q.id, plan_err)
            except Exception as target_db_err:
                logger.warning(
                    "Target database connection unavailable for plan analysis on project %s: %s",
                    project.id,
                    target_db_err,
                )

        await db.flush()

        # 6. Deduplication of Findings
        # Query all findings persisted for this run
        all_run_findings_stmt = (
            select(Finding)
            .where(Finding.analysis_run_id == analysis_run_id)
            .order_by(Finding.created_at.asc())
        )
        run_findings = list((await db.execute(all_run_findings_stmt)).scalars().all())

        # Check existing open findings in prior runs of this project if requested
        prior_open_map: dict[tuple[str, str, int | str], Finding] = {}
        if check_prior_open_findings:
            prior_stmt = (
                select(Finding)
                .join(AnalysisRun, Finding.analysis_run_id == AnalysisRun.id)
                .where(
                    AnalysisRun.project_id == project.id,
                    Finding.analysis_run_id != analysis_run_id,
                )
            )
            prior_findings = (await db.execute(prior_stmt)).scalars().all()
            for pf in prior_findings:
                status = (pf.details_json or {}).get("status", "OPEN")
                if status == "OPEN":
                    prior_open_map[compute_finding_fingerprint(pf)] = pf

        seen_in_this_run: set[tuple[str, str, int | str]] = set()
        unique_active_findings: list[Finding] = []

        for f in run_findings:
            fp = compute_finding_fingerprint(f)

            # Ensure details_json has status = "OPEN" (reassign dict so SQLAlchemy detects mutation)
            curr_details = dict(f.details_json or {})
            if "status" not in curr_details:
                curr_details["status"] = "OPEN"
                f.details_json = curr_details

            # Check duplicate within this run OR duplicate of already open finding in project
            if fp in seen_in_this_run:
                logger.info("Deduplicating intra-run redundant finding %s (%s)", f.id, fp)
                await db.delete(f)
            elif check_prior_open_findings and fp in prior_open_map:
                existing_finding = prior_open_map[fp]
                logger.info(
                    "Deduplicating finding %s matching prior open finding %s (%s); linking to current run",
                    f.id,
                    existing_finding.id,
                    fp,
                )
                await db.delete(f)
                seen_in_this_run.add(fp)
                unique_active_findings.append(existing_finding)
            else:
                seen_in_this_run.add(fp)
                unique_active_findings.append(f)

        await db.flush()

        # Link all unique_active_findings to this run via analysis_run_findings association table
        existing_links_stmt = select(analysis_run_findings.c.finding_id).where(
            analysis_run_findings.c.analysis_run_id == analysis_run_id
        )
        existing_linked_ids = set((await db.execute(existing_links_stmt)).scalars().all())

        for active_f in unique_active_findings:
            if active_f.id not in existing_linked_ids:
                await db.execute(
                    analysis_run_findings.insert().values(
                        analysis_run_id=analysis_run_id,
                        finding_id=active_f.id,
                    )
                )
                existing_linked_ids.add(active_f.id)

        await db.flush()

        # 7. Compute Health Score
        health_score = calculate_health_score(unique_active_findings)
        run.health_score = health_score
        run.status = AnalysisStatus.COMPLETED
        run.completed_at = datetime.now(timezone.utc)

        token = generate_report_token(project.id, run.id)
        base_url = settings.DASHBOARD_BASE_URL.rstrip("/")
        run.report_url = f"{base_url}/report/{run.id}?token={token}"

        await db.commit()
        await db.refresh(run)
        logger.info(
            "Completed analysis run %s (health_score=%.1f, unique_findings=%d)",
            analysis_run_id,
            health_score,
            len(unique_active_findings),
        )
        return run

    except Exception as e:
        logger.exception("Analysis run %s failed: %s", analysis_run_id, e)
        await db.rollback()
        # Mark run as FAILED
        run.status = AnalysisStatus.FAILED
        run.completed_at = datetime.now(timezone.utc)
        db.add(run)
        await db.commit()
        raise


# ==============================================================================
# 4. Asynchronous Background Task Runner
# ==============================================================================
async def run_analysis_pipeline_background(
    analysis_run_id: str,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    """Asynchronous entry point for FastAPI BackgroundTasks with an isolated database session."""
    factory = session_factory or async_session_factory
    async with factory() as session:
        try:
            await run_analysis_pipeline(analysis_run_id=analysis_run_id, db=session)
        except Exception as e:
            logger.error("Background task for run %s encountered error: %s", analysis_run_id, e)
