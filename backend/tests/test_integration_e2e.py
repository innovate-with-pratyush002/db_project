"""End-to-End Integration Test for db-analyzer.

Workflow:
1. Create a Project with target database configuration.
2. Ingest realistic mock queries & executions (parent + child N+1 query loop, repeated query in transaction).
3. Trigger the full analysis pipeline.
4. Verify analysis run status, health score calculation, and generated findings.
5. Mock-verify AI explanation and remediation generation.
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.ai.explanation import clear_explanation_cache, explain_run_findings
from app.ai.llm_client import LLMClient
from app.database.models import (
    AIExplanation,
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingType,
    Project,
    Query,
    QueryExecution,
    Recommendation,
)
from app.services.analysis_service import run_analysis_pipeline
from tests.conftest import test_db_sessionmaker as session_factory


@pytest.mark.asyncio
async def test_end_to_end_analysis_and_ai_explanation_flow():
    """Complete E2E integration test: query ingestion -> detector analysis -> findings -> AI remediation."""
    clear_explanation_cache()

    async with session_factory() as db:
        # Step 1: Create Project
        project_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())

        project = Project(
            id=project_id,
            name="E2E Analytics Pipeline Test",
            description="Testing full query capture, detector analysis, and LLM explanation pipeline",
            api_key_hash="hashed_test_key",
            postgres_connection_config={
                "host": "localhost",
                "port": 5432,
                "database": "target_db",
                "user": "analyzer_user",
                "ssl_mode": "prefer",
            },
        )
        run = AnalysisRun(
            id=run_id,
            project_id=project_id,
            status=AnalysisStatus.PENDING,
        )
        db.add_all([project, run])
        await db.flush()

        # Step 2: Insert Mock Queries & Execution Telemetry
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

        # Query 1: Parent query for N+1
        q_parent_id = str(uuid.uuid4())
        q_parent = Query(
            id=q_parent_id,
            project_id=project_id,
            normalized_pattern="SELECT * FROM customers WHERE active = ?",
            raw_example="SELECT * FROM customers WHERE active = true",
        )
        db.add(q_parent)
        db.add(
            QueryExecution(
                query_id=q_parent_id,
                analysis_run_id=run_id,
                execution_time_ms=10.0,
                timestamp=t0,
                call_location_file="app/services/customer.py",
                call_location_line=15,
            )
        )

        # Query 2: Child query for N+1 (6 executions in quick succession)
        q_child_id = str(uuid.uuid4())
        q_child = Query(
            id=q_child_id,
            project_id=project_id,
            normalized_pattern="SELECT * FROM orders WHERE customer_id = ?",
            raw_example="SELECT * FROM orders WHERE customer_id = 1",
        )
        db.add(q_child)
        for i in range(6):
            db.add(
                QueryExecution(
                    query_id=q_child_id,
                    analysis_run_id=run_id,
                    execution_time_ms=5.0,
                    timestamp=t0 + timedelta(milliseconds=(i + 1) * 20),
                    call_location_file="app/services/customer.py",
                    call_location_line=22,
                )
            )

        # Query 3: Repeated query within a transaction (6 executions)
        q_repeat_id = str(uuid.uuid4())
        q_repeat = Query(
            id=q_repeat_id,
            project_id=project_id,
            normalized_pattern="SELECT * FROM settings WHERE key = ?",
            raw_example="SELECT * FROM settings WHERE key = 'site_theme'",
        )
        db.add(q_repeat)
        for i in range(6):
            db.add(
                QueryExecution(
                    query_id=q_repeat_id,
                    analysis_run_id=run_id,
                    execution_time_ms=2.0,
                    timestamp=t0 + timedelta(milliseconds=200 + i * 10),
                    transaction_id="tx-request-settings",
                    call_location_file="app/middleware/theme.py",
                    call_location_line=10,
                )
            )

        await db.commit()

        # Step 3: Trigger Analysis Pipeline
        completed_run = await run_analysis_pipeline(
            analysis_run_id=run_id,
            db=db,
        )

        # Step 4: Verify Analysis Run Status & Findings
        assert completed_run.status == AnalysisStatus.COMPLETED
        assert completed_run.health_score is not None
        assert 0 <= completed_run.health_score <= 100
        assert completed_run.total_queries_analyzed >= 3

        # Query findings from DB
        findings_stmt = select(Finding).where(Finding.analysis_run_id == run_id)
        findings = list((await db.execute(findings_stmt)).scalars().all())
        assert len(findings) > 0

        finding_types = {f.type for f in findings}
        assert FindingType.N_PLUS_ONE in finding_types or FindingType.REPEATED_QUERY in finding_types

        # Step 5: Mock-Verify AI Explanation and Remediation Generation
        mock_llm_client = LLMClient(api_key="test-key", model="mock-model")
        mock_parsed_data = {
            "explanation": "This query executes iteratively in a tight user loop inside app/services/customer.py:22.",
            "impact": "Causes database round-trip exhaustion and scales linearly O(N) with customer count.",
            "recommendation": "Use joinedload() or selectinload() to eager-load relationships in a single batch query.",
            "suggested_fix": "session.execute(select(Customer).options(selectinload(Customer.orders)))",
        }
        mock_llm_client.generate_chat_completion = AsyncMock(return_value={"data": mock_parsed_data})

        explanations = await explain_run_findings(
            analysis_run_id=run_id,
            db=db,
            llm_client=mock_llm_client,
            auto_commit=True,
        )

        assert len(explanations) > 0
        for exp in explanations:
            assert exp.explanation_text is not None
            assert len(exp.explanation_text) > 0

        # Verify AI explanations and recommendations persisted to database
        ai_exp_stmt = select(AIExplanation).where(
            AIExplanation.finding_id.in_([f.id for f in findings])
        )
        saved_explanations = list((await db.execute(ai_exp_stmt)).scalars().all())
        assert len(saved_explanations) > 0
        assert "customer.py:22" in saved_explanations[0].explanation_text

        rec_stmt = select(Recommendation).where(
            Recommendation.finding_id.in_([f.id for f in findings])
        )
        saved_recs = list((await db.execute(rec_stmt)).scalars().all())
        assert len(saved_recs) > 0
        assert "joinedload" in saved_recs[0].recommendation_text
        assert saved_recs[0].suggested_code is not None
