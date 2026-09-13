"""Tests for Expensive Join, Repeated Query, and Excessive Fetch Detectors."""

import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select

from app.analyzer.plan_analyzer import ExecutionPlanResult, JoinNodeInfo, ScanNodeInfo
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
from app.detectors.excessive_fetch import (
    detect_and_persist_excessive_fetch,
    detect_excessive_fetch,
    inspect_query_fetch,
)
from app.detectors.expensive_join import (
    detect_and_persist_expensive_joins,
    detect_expensive_joins,
)
from app.detectors.repeated_query import (
    detect_and_persist_repeated_queries,
    detect_repeated_queries,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. Expensive Join Detector Tests
# ==============================================================================
class TestExpensiveJoinDetector:
    """Test detect_expensive_joins on execution plans."""

    def test_nested_loop_on_large_table_detected(self):
        """Verify Nested Loop join with large row count triggers EXPENSIVE_JOIN."""
        raw_plan = {
            "Plan": {
                "Node Type": "Nested Loop",
                "Join Type": "Inner",
                "Total Cost": 35000.0,
                "Plan Rows": 25000,
                "Plans": [
                    {
                        "Node Type": "Seq Scan",
                        "Relation Name": "orders",
                        "Total Cost": 10000.0,
                        "Plan Rows": 25000,
                    },
                    {
                        "Node Type": "Index Scan",
                        "Relation Name": "order_items",
                        "Total Cost": 25000.0,
                        "Plan Rows": 1,
                    },
                ],
            }
        }

        plan_result = ExecutionPlanResult(
            query="SELECT * FROM orders o JOIN order_items oi ON o.id = oi.order_id",
            is_select=True,
            analyze_executed=True,
            total_cost=35000.0,
            startup_cost=0.0,
            estimated_rows=25000,
            raw_plan=raw_plan,
        )

        findings = detect_expensive_joins(plan_result)
        assert len(findings) == 1
        f = findings[0]
        assert f.has_nested_loop_on_large_table is True
        assert f.join_count == 1
        assert f.total_join_cost == 35000.0
        assert f.severity in (FindingSeverity.MEDIUM, FindingSeverity.HIGH)
        assert "Nested Loop join operating over" in f.risk_assessment

    def test_cartesian_product_join_triggers_high_severity(self):
        """Verify join without join condition triggers Cartesian product HIGH severity finding."""
        raw_plan = {
            "Plan": {
                "Node Type": "Nested Loop",
                "Total Cost": 60000.0,
                "Plan Rows": 100000,
                "Plans": [
                    {"Node Type": "Seq Scan", "Relation Name": "users", "Total Cost": 500.0, "Plan Rows": 1000},
                    {"Node Type": "Seq Scan", "Relation Name": "roles", "Total Cost": 500.0, "Plan Rows": 100},
                ],
            }
        }

        plan_result = ExecutionPlanResult(
            query="SELECT * FROM users, roles",
            is_select=True,
            analyze_executed=True,
            total_cost=60000.0,
            startup_cost=0.0,
            estimated_rows=100000,
            raw_plan=raw_plan,
        )

        findings = detect_expensive_joins(plan_result)
        assert len(findings) == 1
        assert findings[0].has_cartesian_product is True
        assert findings[0].severity == FindingSeverity.HIGH
        assert "Cartesian product" in findings[0].risk_assessment

    def test_multiple_cascading_joins_detected(self):
        """Verify queries with >=3 joins and high cumulative cost trigger EXPENSIVE_JOIN."""
        raw_plan = {
            "Plan": {
                "Node Type": "Hash Join",
                "Hash Cond": "(a.id = b.a_id)",
                "Total Cost": 4000.0,
                "Plan Rows": 1000,
                "Plans": [
                    {
                        "Node Type": "Hash Join",
                        "Hash Cond": "(b.id = c.b_id)",
                        "Total Cost": 3000.0,
                        "Plan Rows": 1000,
                        "Plans": [
                            {
                                "Node Type": "Merge Join",
                                "Merge Cond": "(c.id = d.c_id)",
                                "Total Cost": 2500.0,
                                "Plan Rows": 1000,
                                "Plans": [
                                    {"Node Type": "Seq Scan", "Relation Name": "c", "Total Cost": 1000.0},
                                    {"Node Type": "Seq Scan", "Relation Name": "d", "Total Cost": 1000.0},
                                ],
                            },
                            {"Node Type": "Seq Scan", "Relation Name": "b", "Total Cost": 1000.0},
                        ],
                    },
                    {"Node Type": "Seq Scan", "Relation Name": "a", "Total Cost": 1000.0},
                ],
            }
        }

        plan_result = ExecutionPlanResult(
            query="SELECT * FROM a JOIN b ON a.id = b.a_id JOIN c ON b.id = c.b_id JOIN d ON c.id = d.c_id",
            is_select=True,
            analyze_executed=True,
            total_cost=9500.0,
            startup_cost=0.0,
            estimated_rows=1000,
            raw_plan=raw_plan,
        )

        findings = detect_expensive_joins(plan_result)
        assert len(findings) == 1
        assert findings[0].join_count == 3
        assert findings[0].total_join_cost == 9500.0

    def test_efficient_single_hash_join_ignored(self):
        """Verify small efficient joins are not flagged as expensive."""
        raw_plan = {
            "Plan": {
                "Node Type": "Hash Join",
                "Hash Cond": "(u.id = o.user_id)",
                "Total Cost": 45.0,  # Far below threshold
                "Plan Rows": 10,
                "Plans": [
                    {"Node Type": "Seq Scan", "Relation Name": "users", "Total Cost": 15.0},
                    {"Node Type": "Seq Scan", "Relation Name": "orders", "Total Cost": 20.0},
                ],
            }
        }

        plan_result = ExecutionPlanResult(
            query="SELECT * FROM users u JOIN orders o ON u.id = o.user_id",
            is_select=True,
            analyze_executed=True,
            total_cost=45.0,
            startup_cost=0.0,
            estimated_rows=10,
            raw_plan=raw_plan,
        )

        findings = detect_expensive_joins(plan_result)
        assert len(findings) == 0


# ==============================================================================
# 2. Repeated Query Detector Tests
# ==============================================================================
class TestRepeatedQueryDetector:
    """Test detect_repeated_queries within transaction and time-window contexts."""

    def test_same_query_repeated_in_transaction(self):
        """Verify identical query pattern running >= 5 times in a single transaction triggers REPEATED_QUERY."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        executions = []
        for i in range(7):
            executions.append(
                {
                    "raw_sql": "SELECT * FROM settings WHERE key = 'site_name'",
                    "execution_time_ms": 1.2,
                    "timestamp": t0 + timedelta(milliseconds=i * 20),
                    "transaction_id": "tx-request-101",
                    "call_location_file": "app/middleware/settings.py",
                    "call_location_line": 15,
                }
            )

        findings = detect_repeated_queries(executions, repeat_threshold=5)
        assert len(findings) == 1
        f = findings[0]
        assert f.repeat_count == 7
        assert f.normalized_pattern == "SELECT * FROM settings WHERE key = ?"
        assert f.context_identifier == "tx-request-101"
        assert f.severity == FindingSeverity.LOW  # 7 repeats -> LOW (>=10 is MEDIUM)
        assert "executed 7 times within a single context" in f.risk_assessment
        assert f.call_locations[0]["file"] == "app/middleware/settings.py"

    def test_repetition_below_threshold_ignored(self):
        """Verify query running fewer than repeat_threshold times is not flagged."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        executions = [
            {"raw_sql": "SELECT * FROM users WHERE id = 1", "transaction_id": "tx-1", "timestamp": t0},
            {"raw_sql": "SELECT * FROM users WHERE id = 1", "transaction_id": "tx-1", "timestamp": t0 + timedelta(milliseconds=10)},
            {"raw_sql": "SELECT * FROM users WHERE id = 1", "transaction_id": "tx-1", "timestamp": t0 + timedelta(milliseconds=20)},
        ]
        # 3 repeats with threshold 5 -> not flagged
        findings = detect_repeated_queries(executions, repeat_threshold=5)
        assert len(findings) == 0

    def test_high_severity_repetition(self):
        """Verify query running >= 20 times in a context gets HIGH severity."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        executions = [
            {
                "raw_sql": "SELECT * FROM permissions WHERE user_id = 42",
                "execution_time_ms": 2.0,
                "timestamp": t0 + timedelta(milliseconds=i * 5),
                "transaction_id": "tx-heavy",
            }
            for i in range(25)
        ]
        findings = detect_repeated_queries(executions, repeat_threshold=5)
        assert len(findings) == 1
        assert findings[0].repeat_count == 25
        assert findings[0].severity == FindingSeverity.HIGH


# ==============================================================================
# 3. Excessive Fetch Detector Tests
# ==============================================================================
class TestExcessiveFetchDetector:
    """Test detect_excessive_fetch AST inspection."""

    def test_inspect_query_fetch_star_and_limit(self):
        """Verify AST extraction detects SELECT * and LIMIT values."""
        q1 = "SELECT * FROM users"
        info1 = inspect_query_fetch(q1)
        assert info1["has_star"] is True
        assert info1["has_limit"] is False
        assert "users" in info1["tables"]

        q2 = "SELECT id, name FROM users LIMIT 20"
        info2 = inspect_query_fetch(q2)
        assert info2["has_star"] is False
        assert info2["has_limit"] is True
        assert info2["limit_val"] == 20

    def test_select_star_on_wide_table_detected(self):
        """Verify SELECT * on a table with >=15 columns triggers EXCESSIVE_FETCH."""
        query = "SELECT * FROM accounts WHERE status = 'ACTIVE'"
        column_counts = {"accounts": 24}  # 24 columns >= 15 threshold

        findings = detect_excessive_fetch(query, column_counts=column_counts, column_threshold=15)
        assert len(findings) == 1
        f = findings[0]
        assert f.has_star_select is True
        assert f.table_name == "accounts"
        assert f.column_count == 24
        assert f.severity == FindingSeverity.MEDIUM
        assert "has 24 columns" in f.risk_assessment

    def test_select_star_with_excessive_rows_detected(self):
        """Verify SELECT * returning >=1,000 rows triggers EXCESSIVE_FETCH."""
        query = "SELECT * FROM orders"
        findings = detect_excessive_fetch(query, rows_returned=15_000, rows_threshold=1000)
        assert len(findings) == 1
        assert findings[0].rows_returned == 15_000
        assert findings[0].severity == FindingSeverity.HIGH  # >=10,000 rows -> HIGH

    def test_specific_projections_not_flagged(self):
        """Verify explicit column projections (not SELECT *) are not flagged even on wide tables."""
        query = "SELECT id, email, created_at FROM accounts WHERE status = 'ACTIVE'"
        column_counts = {"accounts": 40}

        findings = detect_excessive_fetch(query, column_counts=column_counts, rows_returned=50_000)
        assert len(findings) == 0


# ==============================================================================
# 4. Database Persistence Integration Tests
# ==============================================================================
class TestDetectorsPersistence:
    """Test database persistence for all 3 detectors."""

    @pytest.mark.asyncio
    async def test_detect_and_persist_all_three_detectors(self):
        """Verify EXPENSIVE_JOIN, REPEATED_QUERY, and EXCESSIVE_FETCH findings are saved in DB."""
        async with session_factory() as session:
            # 1. Setup Project & AnalysisRun
            project = Project(id=str(uuid.uuid4()), name="Multi Detector DB Test")
            session.add(project)
            await session.flush()

            run = AnalysisRun(id=str(uuid.uuid4()), project_id=project.id, status=AnalysisStatus.RUNNING)
            session.add(run)
            await session.commit()

            # 2. Persist Expensive Join
            join_plan = ExecutionPlanResult(
                query="SELECT * FROM a, b",
                is_select=True,
                analyze_executed=True,
                total_cost=75000.0,
                startup_cost=0.0,
                estimated_rows=50000,
                raw_plan={
                    "Plan": {
                        "Node Type": "Nested Loop",
                        "Total Cost": 75000.0,
                        "Plan Rows": 50000,
                        "Plans": [{"Node Type": "Seq Scan"}, {"Node Type": "Seq Scan"}],
                    }
                },
            )
            join_findings = await detect_and_persist_expensive_joins(
                db=session,
                analysis_run_id=run.id,
                plan_result=join_plan,
                auto_commit=True,
            )
            assert len(join_findings) == 1
            assert join_findings[0].type == FindingType.EXPENSIVE_JOIN

            # 3. Persist Repeated Query
            query_record = Query(
                id=str(uuid.uuid4()),
                project_id=project.id,
                normalized_pattern="SELECT * FROM configs WHERE key = ?",
                raw_example="SELECT * FROM configs WHERE key = 'timeout'",
            )
            session.add(query_record)
            await session.flush()

            t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
            for i in range(8):
                session.add(
                    QueryExecution(
                        id=str(uuid.uuid4()),
                        query_id=query_record.id,
                        analysis_run_id=run.id,
                        execution_time_ms=1.0,
                        timestamp=t0 + timedelta(milliseconds=i * 5),
                        transaction_id="tx-repeat-test",
                        call_location_file="app/config.py",
                        call_location_line=45,
                    )
                )
            await session.commit()

            rep_findings = await detect_and_persist_repeated_queries(
                db=session,
                analysis_run_id=run.id,
                repeat_threshold=5,
                auto_commit=True,
            )
            assert len(rep_findings) == 1
            assert rep_findings[0].type == FindingType.REPEATED_QUERY

            # 4. Persist Excessive Fetch
            fetch_findings = await detect_and_persist_excessive_fetch(
                db=session,
                analysis_run_id=run.id,
                query="SELECT * FROM wide_customers",
                column_counts={"wide_customers": 28},
                column_threshold=15,
                auto_commit=True,
            )
            assert len(fetch_findings) == 1
            assert fetch_findings[0].type == FindingType.EXCESSIVE_FETCH

            # 5. Verify total findings and recommendations in database
            all_findings = (
                await session.execute(
                    select(Finding).where(Finding.analysis_run_id == run.id)
                )
            ).scalars().all()
            assert len(all_findings) == 3

            types = {f.type for f in all_findings}
            assert types == {
                FindingType.EXPENSIVE_JOIN,
                FindingType.REPEATED_QUERY,
                FindingType.EXCESSIVE_FETCH,
            }

            all_recs = (
                await session.execute(
                    select(Recommendation).where(
                        Recommendation.finding_id.in_([f.id for f in all_findings])
                    )
                )
            ).scalars().all()
            assert len(all_recs) == 3
