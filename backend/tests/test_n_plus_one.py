"""Tests for N+1 Query Detector and Scalability Projection Engine."""

import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select

from app.database.models import (
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Query,
    QueryExecution,
    Recommendation,
)
from app.detectors.n_plus_one import (
    SCALABILITY_DISCLAIMER,
    calculate_n_plus_one_severity,
    compute_scalability_projections,
    detect_and_persist_n_plus_one,
    detect_n_plus_one_patterns,
    format_duration,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. In-Memory N+1 Pattern Detection Tests
# ==============================================================================
class TestNPlusOneDetection:
    """Test in-memory pattern detection on simulated query traces."""

    def test_classic_n_plus_one_users_and_orders(self):
        """Simulate doc's example: 1 users query followed by 50 orders queries."""
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        simulated_trace = [
            # 1 Parent query
            {
                "raw_sql": "SELECT * FROM users WHERE active = true",
                "execution_time_ms": 15.0,
                "timestamp": t0,
                "call_location_file": "app/views/users.py",
                "call_location_line": 28,
            }
        ]

        # 50 Child queries
        for idx in range(1, 51):
            simulated_trace.append(
                {
                    "raw_sql": f"SELECT * FROM orders WHERE user_id = {idx}",
                    "execution_time_ms": 2.5,
                    "timestamp": t0 + timedelta(milliseconds=idx * 10),
                    "call_location_file": "app/views/users.py",
                    "call_location_line": 35,
                }
            )

        results = detect_n_plus_one_patterns(simulated_trace, threshold=3)
        assert len(results) == 1

        pattern = results[0]
        assert pattern.parent_query == "SELECT * FROM users WHERE active = true"
        assert pattern.parent_pattern == "SELECT * FROM users WHERE active = ?"
        assert pattern.child_pattern == "SELECT * FROM orders WHERE user_id = ?"
        assert pattern.occurrence_count == 50
        assert pattern.file_path == "app/views/users.py"
        assert pattern.line_number == 35
        assert pattern.parent_file_path == "app/views/users.py"
        assert pattern.parent_line_number == 28
        assert pattern.total_duration_ms == 125.0
        assert pattern.avg_duration_ms == 2.5
        assert pattern.severity == FindingSeverity.MEDIUM  # 10 to 50 is MEDIUM

        # Verify projections
        assert len(pattern.projections) == 3
        v10k = next(p for p in pattern.projections if p.volume == 10_000)
        assert v10k.projected_queries == 10_000
        assert v10k.estimated_duration_ms == 25000.0
        assert v10k.formatted_duration == "25.0s"

        v100k = next(p for p in pattern.projections if p.volume == 100_000)
        assert v100k.projected_queries == 100_000
        assert v100k.estimated_duration_ms == 250000.0
        assert v100k.formatted_duration == "4.2m"

        # Verify details_json serialization
        details = pattern.to_details_dict()
        assert details["detector"] == "N_PLUS_ONE"
        assert details["occurrence_count"] == 50
        assert details["call_location"]["file"] == "app/views/users.py"
        assert details["disclaimer"] == SCALABILITY_DISCLAIMER

    def test_severity_scoring_rules(self):
        """Verify severity levels: >50 = HIGH, 10-50 = MEDIUM, <10 = LOW."""
        assert calculate_n_plus_one_severity(51) == FindingSeverity.HIGH
        assert calculate_n_plus_one_severity(100) == FindingSeverity.HIGH

        assert calculate_n_plus_one_severity(50) == FindingSeverity.MEDIUM
        assert calculate_n_plus_one_severity(10) == FindingSeverity.MEDIUM
        assert calculate_n_plus_one_severity(25) == FindingSeverity.MEDIUM

        assert calculate_n_plus_one_severity(9) == FindingSeverity.LOW
        assert calculate_n_plus_one_severity(3) == FindingSeverity.LOW

    def test_threshold_enforcement(self):
        """Verify queries below the threshold are not flagged as N+1."""
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        trace = [
            {"raw_sql": "SELECT * FROM posts", "timestamp": t0},
            {"raw_sql": "SELECT * FROM comments WHERE post_id = 1", "timestamp": t0 + timedelta(milliseconds=10)},
            {"raw_sql": "SELECT * FROM comments WHERE post_id = 2", "timestamp": t0 + timedelta(milliseconds=20)},
        ]
        # Only 2 child queries with threshold=3: should not detect
        assert len(detect_n_plus_one_patterns(trace, threshold=3)) == 0

        # With threshold=2: should detect
        assert len(detect_n_plus_one_patterns(trace, threshold=2)) == 1

    def test_time_window_expiration(self):
        """Verify child queries spaced further apart than time_window_seconds do not trigger N+1."""
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        # Consecutive queries spaced 5 seconds apart (default window: 2.0s)
        trace = [
            {"raw_sql": "SELECT * FROM articles", "timestamp": t0},
            {"raw_sql": "SELECT * FROM tags WHERE article_id = 1", "timestamp": t0 + timedelta(seconds=1)},
            {"raw_sql": "SELECT * FROM tags WHERE article_id = 2", "timestamp": t0 + timedelta(seconds=7)},
            {"raw_sql": "SELECT * FROM tags WHERE article_id = 3", "timestamp": t0 + timedelta(seconds=15)},
        ]
        # Spaced out executions should not be flagged as an N+1 loop
        assert len(detect_n_plus_one_patterns(trace, threshold=3, time_window_seconds=2.0)) == 0

    def test_identical_parent_and_child_not_flagged_as_n_plus_one(self):
        """Verify repeated query executions without a distinct parent are not flagged as N+1."""
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        trace = [
            {"raw_sql": "SELECT * FROM settings WHERE key = 'site_name'", "timestamp": t0},
            {"raw_sql": "SELECT * FROM settings WHERE key = 'site_name'", "timestamp": t0 + timedelta(milliseconds=10)},
            {"raw_sql": "SELECT * FROM settings WHERE key = 'site_name'", "timestamp": t0 + timedelta(milliseconds=20)},
            {"raw_sql": "SELECT * FROM settings WHERE key = 'site_name'", "timestamp": t0 + timedelta(milliseconds=30)},
        ]
        # All have the same pattern (no parent/child relationship): should not be flagged as N_PLUS_ONE
        assert len(detect_n_plus_one_patterns(trace, threshold=3)) == 0

    def test_duration_formatter(self):
        """Verify format_duration converts milliseconds into readable units."""
        assert format_duration(50.0) == "50.0ms"
        assert format_duration(1500.0) == "1.5s"
        assert format_duration(120_000.0) == "2.0m"
        assert format_duration(7_200_000.0) == "2.0h"


# ==============================================================================
# 2. Database Persistence Integration Tests
# ==============================================================================
class TestDetectAndPersistNPlusOne:
    """Test detect_and_persist_n_plus_one persisting Findings into analyzer database."""

    @pytest.mark.asyncio
    async def test_detect_and_persist_saves_findings_and_recommendations(self):
        """Verify findings table and recommendations table are populated on detection."""
        async with session_factory() as session:
            # 1. Setup Project & AnalysisRun
            project = Project(id=str(uuid.uuid4()), name="N+1 DB Test Project")
            session.add(project)
            await session.flush()

            run = AnalysisRun(
                id=str(uuid.uuid4()),
                project_id=project.id,
                status=AnalysisStatus.RUNNING,
            )
            session.add(run)
            await session.flush()

            # 2. Setup Parent Query
            parent_query = Query(
                id=str(uuid.uuid4()),
                project_id=project.id,
                normalized_pattern="SELECT * FROM departments WHERE active = ?",
                raw_example="SELECT * FROM departments WHERE active = true",
            )
            # Setup Child Query
            child_query = Query(
                id=str(uuid.uuid4()),
                project_id=project.id,
                normalized_pattern="SELECT * FROM employees WHERE department_id = ?",
                raw_example="SELECT * FROM employees WHERE department_id = 1",
            )
            session.add_all([parent_query, child_query])
            await session.flush()

            # 3. Create 1 Parent Execution + 60 Child Executions (HIGH severity)
            t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
            parent_exec = QueryExecution(
                id=str(uuid.uuid4()),
                query_id=parent_query.id,
                analysis_run_id=run.id,
                execution_time_ms=8.0,
                timestamp=t0,
                call_location_file="app/departments.py",
                call_location_line=12,
            )
            session.add(parent_exec)

            for idx in range(1, 61):
                child_exec = QueryExecution(
                    id=str(uuid.uuid4()),
                    query_id=child_query.id,
                    analysis_run_id=run.id,
                    execution_time_ms=1.5,
                    timestamp=t0 + timedelta(milliseconds=idx * 5),
                    call_location_file="app/departments.py",
                    call_location_line=24,
                )
                session.add(child_exec)

            await session.commit()

            # 4. Run detector service
            findings = await detect_and_persist_n_plus_one(
                db=session,
                analysis_run_id=run.id,
                threshold=3,
                auto_commit=True,
            )

            # 5. Verify returned Findings
            assert len(findings) == 1
            finding = findings[0]
            assert finding.type == FindingType.N_PLUS_ONE
            assert finding.severity == FindingSeverity.HIGH  # 60 > 50 -> HIGH
            assert finding.file_path == "app/departments.py"
            assert finding.line_number == 24
            assert finding.details_json["occurrence_count"] == 60
            assert finding.details_json["parent_pattern"] == "SELECT * FROM departments WHERE active = ?"
            assert finding.details_json["child_pattern"] == "SELECT * FROM employees WHERE department_id = ?"

            # 6. Verify database records
            saved_findings = (
                await session.execute(
                    select(Finding).where(Finding.analysis_run_id == run.id)
                )
            ).scalars().all()
            assert len(saved_findings) == 1

            # 7. Verify recommendations generated
            recs = (
                await session.execute(
                    select(Recommendation).where(Recommendation.finding_id == finding.id)
                )
            ).scalars().all()
            assert len(recs) == 1
            assert "selectinload()" in recs[0].recommendation_text or "joinedload()" in recs[0].recommendation_text
