"""End-to-end tests for Analysis Orchestration Service & API endpoints."""

import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import func, select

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
from app.services.analysis_service import (
    calculate_health_score,
    compute_finding_fingerprint,
    run_analysis_pipeline,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. Health Score Unit Tests
# ==============================================================================
class TestHealthScoreCalculation:
    """Test health score formula: Base 100, HIGH -8, MEDIUM -4, LOW -1, floor at 0."""

    def test_perfect_score_zero_findings(self):
        """Zero findings should yield a perfect 100.0 health score."""
        assert calculate_health_score([]) == 100.0

    def test_weighted_penalties(self):
        """Verify deductions: 2 HIGH (-16), 3 MEDIUM (-12), 1 LOW (-1) -> 71.0."""
        findings = [
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.N_PLUS_ONE,
                severity=FindingSeverity.HIGH,
            ),
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.DEADLOCK_RISK,
                severity=FindingSeverity.HIGH,
            ),
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.EXPENSIVE_JOIN,
                severity=FindingSeverity.MEDIUM,
            ),
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.REPEATED_QUERY,
                severity=FindingSeverity.MEDIUM,
            ),
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.LONG_TRANSACTION,
                severity=FindingSeverity.MEDIUM,
            ),
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.SEQUENTIAL_SCAN,
                severity=FindingSeverity.LOW,
            ),
        ]
        score = calculate_health_score(findings)
        # 100 - (2*8 + 3*4 + 1*1) = 100 - (16 + 12 + 1) = 71.0
        assert score == 71.0

    def test_floor_at_zero_minimum(self):
        """Heavy penalties must floor at 0.0 and never produce negative scores."""
        many_high_findings = [
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.DEADLOCK_RISK,
                severity=FindingSeverity.HIGH,
            )
            for _ in range(15)  # 15 * 8 = 120 points penalty
        ]
        score = calculate_health_score(many_high_findings)
        assert score == 0.0

    def test_custom_configurable_weights(self):
        """Verify custom weight parameters override defaults."""
        findings = [
            Finding(
                id=str(uuid.uuid4()),
                analysis_run_id="run-1",
                type=FindingType.N_PLUS_ONE,
                severity=FindingSeverity.HIGH,
            )
        ]
        # Custom: Base 80, High penalty 10 -> 70.0
        score = calculate_health_score(findings, base_score=80.0, penalty_high=10.0)
        assert score == 70.0


# ==============================================================================
# 2. Finding Deduplication Unit Tests
# ==============================================================================
class TestFindingDeduplication:
    """Test fingerprint calculation and deduplication logic."""

    def test_fingerprint_file_line(self):
        """Verify fingerprint extracts type, file_path, and line_number."""
        f = Finding(
            id="f-1",
            analysis_run_id="run-1",
            type=FindingType.N_PLUS_ONE,
            severity=FindingSeverity.HIGH,
            file_path="app/views.py",
            line_number=42,
        )
        assert compute_finding_fingerprint(f) == ("N_PLUS_ONE", "app/views.py", 42)

    def test_fingerprint_fallback_pattern(self):
        """Verify fallback when file_path or line_number is absent."""
        f = Finding(
            id="f-2",
            analysis_run_id="run-1",
            type=FindingType.SEQUENTIAL_SCAN,
            severity=FindingSeverity.MEDIUM,
            file_path=None,
            line_number=None,
            details_json={"table_name": "orders"},
        )
        assert compute_finding_fingerprint(f) == ("SEQUENTIAL_SCAN", "pattern", "orders")


# ==============================================================================
# 3. End-to-End Analysis Pipeline Test
# ==============================================================================
class TestEndToEndAnalysisPipeline:
    """End-to-end integration: fake queries -> run analysis pipeline -> verify findings & health score."""

    @pytest.mark.asyncio
    async def test_full_pipeline_orchestration(self):
        project_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())

        async with session_factory() as db:
            # 1. Setup Project and Run
            project = Project(id=project_id, name="E2E Test Project")
            run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.PENDING)
            db.add_all([project, run])
            await db.flush()

            t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

            # 2. Query 1: Parent query for N+1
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

            # 3. Query 2: Child query for N+1 (5 executions)
            q_child_id = str(uuid.uuid4())
            q_child = Query(
                id=q_child_id,
                project_id=project_id,
                normalized_pattern="SELECT * FROM orders WHERE customer_id = ?",
                raw_example="SELECT * FROM orders WHERE customer_id = 1",
            )
            db.add(q_child)
            for i in range(5):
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

            # 4. Query 3: Repeated query within a transaction (6 executions)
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

            # 5. Queries 4 & 5: Long transaction and Conflicting lock order
            # Tx A: updates users then orders (> 1.2s duration)
            q_upd_user_id = str(uuid.uuid4())
            q_upd_user = Query(
                id=q_upd_user_id,
                project_id=project_id,
                normalized_pattern="UPDATE users SET status = ? WHERE id = ?",
                raw_example="UPDATE users SET status = 'active' WHERE id = 1",
            )
            q_upd_order_id = str(uuid.uuid4())
            q_upd_order = Query(
                id=q_upd_order_id,
                project_id=project_id,
                normalized_pattern="UPDATE orders SET status = ? WHERE id = ?",
                raw_example="UPDATE orders SET status = 'processed' WHERE id = 10",
            )
            db.add_all([q_upd_user, q_upd_order])

            # Tx A: users -> orders (takes 1.5s total)
            db.add(
                QueryExecution(
                    query_id=q_upd_user_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(seconds=1),
                    transaction_id="tx-order-flow",
                    call_location_file="app/services/checkout.py",
                    call_location_line=50,
                )
            )
            db.add(
                QueryExecution(
                    query_id=q_upd_order_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(seconds=2.5),  # 1.5s duration
                    transaction_id="tx-order-flow",
                    call_location_file="app/services/checkout.py",
                    call_location_line=60,
                )
            )

            # Tx B: orders -> users (opposite order!)
            db.add(
                QueryExecution(
                    query_id=q_upd_order_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(seconds=3),
                    transaction_id="tx-refund-flow",
                    call_location_file="app/services/refund.py",
                    call_location_line=30,
                )
            )
            db.add(
                QueryExecution(
                    query_id=q_upd_user_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(seconds=3.1),
                    transaction_id="tx-refund-flow",
                    call_location_file="app/services/refund.py",
                    call_location_line=40,
                )
            )

            await db.commit()

            # 6. Execute full pipeline
            completed_run = await run_analysis_pipeline(analysis_run_id=run_id, db=db)

            # 7. Assertions on completed run
            assert completed_run.status == AnalysisStatus.COMPLETED
            assert completed_run.completed_at is not None
            assert completed_run.total_queries_analyzed == 16  # 1 parent + 5 child + 6 repeat + 2 txA + 2 txB
            assert completed_run.health_score is not None
            assert completed_run.health_score < 100.0  # Penalties applied

            # 8. Verify generated findings
            findings_stmt = select(Finding).where(Finding.analysis_run_id == run_id)
            findings = list((await db.execute(findings_stmt)).scalars().all())
            assert len(findings) > 0

            finding_types = {f.type for f in findings}
            # Should contain N_PLUS_ONE, REPEATED_QUERY, LONG_TRANSACTION, and DEADLOCK_RISK
            assert FindingType.N_PLUS_ONE in finding_types
            assert FindingType.REPEATED_QUERY in finding_types
            assert FindingType.LONG_TRANSACTION in finding_types
            assert FindingType.DEADLOCK_RISK in finding_types

            # Verify deduplication: every finding in run has a unique fingerprint
            fps = [compute_finding_fingerprint(f) for f in findings]
            assert len(fps) == len(set(fps))

            # Verify each finding has details_json with status = "OPEN"
            for f in findings:
                assert f.details_json.get("status") == "OPEN"

    @pytest.mark.asyncio
    async def test_deduplication_preserves_findings_and_health_score_in_subsequent_run(self):
        """Verify that when an N+1 finding is detected again in a subsequent run:
        1. Deduplication prevents duplicate row in findings table.
        2. The second run still reflects the HIGH severity finding in its health score and findings list.
        """
        project_id = str(uuid.uuid4())
        run1_id = str(uuid.uuid4())
        run2_id = str(uuid.uuid4())

        async with session_factory() as db:
            project = Project(id=project_id, name="Deduplication Test Project")
            run1 = AnalysisRun(id=run1_id, project_id=project_id, status=AnalysisStatus.PENDING)
            db.add_all([project, run1])
            await db.flush()

            t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

            # Query 1: Parent
            q_parent = Query(
                id=str(uuid.uuid4()),
                project_id=project_id,
                normalized_pattern="SELECT * FROM users WHERE active = ?",
                raw_example="SELECT * FROM users WHERE active = true",
            )
            # Query 2: Child
            q_child = Query(
                id=str(uuid.uuid4()),
                project_id=project_id,
                normalized_pattern="SELECT * FROM orders WHERE user_id = ?",
                raw_example="SELECT * FROM orders WHERE user_id = 1",
            )
            db.add_all([q_parent, q_child])
            await db.flush()

            # Executions for Run 1
            db.add(
                QueryExecution(
                    query_id=q_parent.id,
                    analysis_run_id=run1_id,
                    execution_time_ms=10.0,
                    timestamp=t0,
                    call_location_file="app/views.py",
                    call_location_line=42,
                )
            )
            for i in range(55):
                db.add(
                    QueryExecution(
                        query_id=q_child.id,
                        analysis_run_id=run1_id,
                        execution_time_ms=5.0,
                        timestamp=t0 + timedelta(milliseconds=(i + 1) * 20),
                        call_location_file="app/views.py",
                        call_location_line=45,
                    )
                )
            await db.commit()

            # Run 1 execution
            completed_run1 = await run_analysis_pipeline(analysis_run_id=run1_id, db=db, check_prior_open_findings=True)
            assert completed_run1.status == AnalysisStatus.COMPLETED
            assert completed_run1.health_score < 100.0

            # Verify finding created in DB
            findings_run1_stmt = (
                select(Finding)
                .join(analysis_run_findings, Finding.id == analysis_run_findings.c.finding_id)
                .where(analysis_run_findings.c.analysis_run_id == run1_id)
            )
            findings_run1 = list((await db.execute(findings_run1_stmt)).scalars().all())
            n1_finding1 = next((f for f in findings_run1 if f.type == FindingType.N_PLUS_ONE), None)
            assert n1_finding1 is not None
            assert n1_finding1.severity == FindingSeverity.HIGH

            # Count total rows in findings table for this project
            count_findings_stmt = select(func.count(Finding.id)).where(Finding.analysis_run_id == run1_id)
            total_findings_db_run1 = (await db.execute(count_findings_stmt)).scalar_one()
            assert total_findings_db_run1 >= 1

            # --- Now Run 2 on the SAME unchanged code ---
            run2 = AnalysisRun(id=run2_id, project_id=project_id, status=AnalysisStatus.PENDING)
            db.add(run2)
            await db.flush()

            t1 = t0 + timedelta(hours=1)
            # Executions for Run 2 (same queries, same file and line)
            db.add(
                QueryExecution(
                    query_id=q_parent.id,
                    analysis_run_id=run2_id,
                    execution_time_ms=10.0,
                    timestamp=t1,
                    call_location_file="app/views.py",
                    call_location_line=42,
                )
            )
            for i in range(55):
                db.add(
                    QueryExecution(
                        query_id=q_child.id,
                        analysis_run_id=run2_id,
                        execution_time_ms=5.0,
                        timestamp=t1 + timedelta(milliseconds=(i + 1) * 20),
                        call_location_file="app/views.py",
                        call_location_line=45,
                    )
                )
            await db.commit()

            # Run 2 execution
            completed_run2 = await run_analysis_pipeline(analysis_run_id=run2_id, db=db, check_prior_open_findings=True)
            assert completed_run2.status == AnalysisStatus.COMPLETED

            # Crucial assertion 1: Health score of Run 2 must NOT be 100.0 / healthy!
            # It must match the penalized health score reflecting all active findings
            assert completed_run2.health_score == completed_run1.health_score
            assert completed_run2.health_score < 100.0

            # Crucial assertion 2: No duplicate database row in findings table!
            total_findings_all = (await db.execute(select(func.count(Finding.id)).where(Finding.analysis_run_id.in_([run1_id, run2_id])))).scalar_one()
            assert total_findings_all == total_findings_db_run1  # No duplicate rows created in DB

            # Crucial assertion 3: Run 2's associated findings list still reflects the HIGH N+1 finding!
            findings_run2_stmt = (
                select(Finding)
                .join(analysis_run_findings, Finding.id == analysis_run_findings.c.finding_id)
                .where(analysis_run_findings.c.analysis_run_id == run2_id)
            )
            findings_run2 = list((await db.execute(findings_run2_stmt)).scalars().all())
            n1_finding2 = next((f for f in findings_run2 if f.type == FindingType.N_PLUS_ONE), None)
            assert n1_finding2 is not None
            assert n1_finding2.id == n1_finding1.id
            assert n1_finding2.severity == FindingSeverity.HIGH


# ==============================================================================
# 4. FastAPI Endpoint Integration Tests
# ==============================================================================
class TestAnalysisApiEndpoints:
    """Test POST /api/v1/projects/{project_id}/analyze and GET /{project_id}/runs/{run_id}."""

    @pytest.mark.asyncio
    async def test_trigger_analysis_background_task(self, async_client):
        """Verify POST /projects/{project_id}/analyze enqueues background run and returns 202."""
        # 1. Create a project
        resp_create = await async_client.post(
            "/api/v1/projects",
            json={"name": "API Test Project", "description": "Testing background analysis"},
        )
        assert resp_create.status_code == 201
        project_data = resp_create.json()
        project_id = project_data["id"]
        api_key = project_data["api_key"]

        # 2. Trigger analysis
        resp_analyze = await async_client.post(
            f"/api/v1/projects/{project_id}/analyze",
            headers={"X-API-Key": api_key},
        )
        assert resp_analyze.status_code == 202
        analyze_data = resp_analyze.json()
        assert "analysis_run_id" in analyze_data
        assert analyze_data["project_id"] == project_id
        assert analyze_data["status"] == "PENDING"
        run_id = analyze_data["analysis_run_id"]

        # 3. Check run status endpoint
        resp_status = await async_client.get(
            f"/api/v1/projects/{project_id}/runs/{run_id}",
            headers={"X-API-Key": api_key},
        )
        assert resp_status.status_code == 200
        run_status_data = resp_status.json()
        assert run_status_data["id"] == run_id
        assert run_status_data["project_id"] == project_id
        assert "status" in run_status_data

    @pytest.mark.asyncio
    async def test_trigger_analysis_nonexistent_project_404(self, async_client):
        """Verify triggering analysis on nonexistent project returns 404."""
        resp_create = await async_client.post(
            "/api/v1/projects",
            json={"name": "Auth Project For 404 Check"},
        )
        assert resp_create.status_code == 201
        api_key = resp_create.json()["api_key"]

        resp = await async_client.post(
            f"/api/v1/projects/{uuid.uuid4()}/analyze",
            headers={"X-API-Key": api_key},
        )
        assert resp.status_code == 404
