"""Tests for Missing Index Detector and Sequential Scan Detector."""

import uuid
from unittest.mock import AsyncMock, MagicMock
import pytest
from sqlalchemy import select

from app.analyzer.plan_analyzer import ExecutionPlanResult, ScanNodeInfo
from app.database.models import (
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Recommendation,
)
from app.detectors.index_detector import (
    detect_and_persist_missing_indexes,
    detect_missing_indexes,
    extract_filter_columns,
    is_column_indexed,
)
from app.detectors.sequential_scan import (
    detect_and_persist_sequential_scans,
    detect_sequential_scans,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. Missing Index Detector Tests
# ==============================================================================
class TestMissingIndexDetector:
    """Test detect_missing_indexes on execution plans and table metadata."""

    def test_extract_filter_columns_from_where_and_join(self):
        """Verify AST extraction of candidate filter and join columns."""
        sql = (
            "SELECT u.name, o.total "
            "FROM users u "
            "JOIN orders o ON u.id = o.user_id "
            "WHERE u.email = 'alice@example.com' AND o.status = 'COMPLETED'"
        )
        cols = extract_filter_columns(sql)
        assert len(cols) == 4
        col_tuples = {(c["table"], c["column"], c["clause"]) for c in cols}
        assert ("users", "email", "WHERE") in col_tuples
        assert ("orders", "status", "WHERE") in col_tuples
        assert ("users", "id", "JOIN") in col_tuples
        assert ("orders", "user_id", "JOIN") in col_tuples

    def test_is_column_indexed_detection(self):
        """Verify checking whether a column is covered by existing index definitions."""
        index_defs = [
            "CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id)",
            "CREATE INDEX idx_users_email_lower ON public.users USING btree (lower(email))",
            "CREATE INDEX idx_orders_user_created ON public.orders USING btree (user_id, created_at)",
        ]
        assert is_column_indexed("id", index_defs) is True
        assert is_column_indexed("email", index_defs) is True
        assert is_column_indexed("user_id", index_defs) is True
        assert is_column_indexed("created_at", index_defs) is True
        assert is_column_indexed("phone_number", index_defs) is False

    @pytest.mark.asyncio
    async def test_doc_example_5m_users_table_unindexed_email(self):
        """Doc's example: 5M row users table with unindexed email column generates MISSING_INDEX finding."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM users WHERE email = 'test@example.com'",
            is_select=True,
            analyze_executed=True,
            total_cost=150000.0,
            startup_cost=0.0,
            estimated_rows=1,
            actual_rows=1,
            has_sequential_scan=True,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="users",
                    filter="(email = 'test@example.com')",
                    rows_estimated=5_000_000,
                    rows_actual=1,
                    total_cost=150000.0,
                )
            ],
        )

        metadata = {
            "users": {
                "row_count": 5_000_000,
                "indexes": [
                    {"indexname": "users_pkey", "indexdef": "CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id)"}
                ],
            }
        }

        findings = await detect_missing_indexes(
            plan_result=plan_result,
            table_metadata=metadata,
            row_count_threshold=10_000,
        )

        assert len(findings) == 1
        finding = findings[0]
        assert finding.table_name == "users"
        assert finding.column_name == "email"
        assert finding.table_row_count == 5_000_000
        assert finding.estimated_rows_scanned == 5_000_000
        assert finding.severity == FindingSeverity.HIGH
        assert "CREATE INDEX CONCURRENTLY" in finding.suggested_index_ddl
        assert "Possible performance risk" in finding.risk_assessment

        details = finding.to_details_dict()
        assert details["detector"] == "MISSING_INDEX"
        assert "Possible risk" in details["confidence_note"]

    @pytest.mark.asyncio
    async def test_indexed_column_produces_no_finding(self):
        """Verify that when the column is indexed, no MISSING_INDEX finding is generated."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM users WHERE email = 'test@example.com'",
            is_select=True,
            analyze_executed=True,
            total_cost=8.5,
            startup_cost=0.29,
            estimated_rows=1,
            actual_rows=1,
            has_sequential_scan=False,
            scans=[
                ScanNodeInfo(
                    node_type="Index Scan",
                    relation_name="users",
                    index_name="idx_users_email",
                    rows_estimated=1,
                    rows_actual=1,
                    total_cost=8.5,
                )
            ],
        )

        metadata = {
            "users": {
                "row_count": 5_000_000,
                "indexes": [
                    {"indexname": "users_pkey", "indexdef": "CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id)"},
                    {"indexname": "idx_users_email", "indexdef": "CREATE INDEX idx_users_email ON public.users USING btree (email)"},
                ],
            }
        }

        findings = await detect_missing_indexes(
            plan_result=plan_result,
            table_metadata=metadata,
            row_count_threshold=10_000,
        )
        assert len(findings) == 0

    @pytest.mark.asyncio
    async def test_small_table_below_threshold_produces_no_finding(self):
        """Verify unindexed columns on tables smaller than row_count_threshold are ignored."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM roles WHERE code = 'ADMIN'",
            is_select=True,
            analyze_executed=True,
            total_cost=1.5,
            startup_cost=0.0,
            estimated_rows=1,
            actual_rows=1,
            has_sequential_scan=True,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="roles",
                    filter="(code = 'ADMIN')",
                    rows_estimated=25,
                    rows_actual=1,
                    total_cost=1.5,
                )
            ],
        )

        metadata = {
            "roles": {
                "row_count": 25,  # Far below 10,000 threshold
                "indexes": [],
            }
        }

        findings = await detect_missing_indexes(
            plan_result=plan_result,
            table_metadata=metadata,
            row_count_threshold=10_000,
        )
        assert len(findings) == 0


# ==============================================================================
# 2. Sequential Scan Detector Tests
# ==============================================================================
class TestSequentialScanDetector:
    """Test detect_sequential_scans context-awareness and selectivity scoring."""

    def test_doc_example_5m_users_high_selectivity_seq_scan(self):
        """Doc's example: 5M row users table returning 1 row via Seq Scan -> HIGH severity."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM users WHERE email = 'test@example.com'",
            is_select=True,
            analyze_executed=True,
            total_cost=125000.0,
            startup_cost=0.0,
            estimated_rows=1,
            actual_rows=1,
            has_sequential_scan=True,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="users",
                    filter="(email = 'test@example.com')",
                    rows_estimated=5_000_000,
                    rows_actual=1,
                    total_cost=125000.0,
                )
            ],
        )

        findings = detect_sequential_scans(
            plan_result=plan_result,
            table_row_counts={"users": 5_000_000},
            small_table_threshold=1_000,
        )

        assert len(findings) == 1
        finding = findings[0]
        assert finding.table_name == "users"
        assert finding.scanned_rows == 5_000_000
        assert finding.returned_rows == 1
        assert finding.selectivity_ratio == 1 / 5_000_000
        assert finding.severity == FindingSeverity.HIGH
        assert "Possible performance risk" in finding.risk_assessment

        details = finding.to_details_dict()
        assert details["detector"] == "SEQUENTIAL_SCAN"
        assert "Context: Sequential scans are normal and optimal for small tables" in details["context_note"]

    def test_context_awareness_small_table_ignored(self):
        """Context-Aware Rule (section 2.4): Small tables (<1,000 rows) must NOT be flagged."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM country_codes WHERE code = 'US'",
            is_select=True,
            analyze_executed=True,
            total_cost=4.25,
            startup_cost=0.0,
            estimated_rows=1,
            actual_rows=1,
            has_sequential_scan=True,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="country_codes",
                    filter="(code = 'US')",
                    rows_estimated=250,
                    rows_actual=1,
                    total_cost=4.25,
                )
            ],
        )

        findings = detect_sequential_scans(
            plan_result=plan_result,
            table_row_counts={"country_codes": 250},
            small_table_threshold=1_000,
        )
        # Small table (<1000 rows) is NOT flagged as a problem
        assert len(findings) == 0

    def test_low_selectivity_scan_generates_low_severity(self):
        """When query returns a large portion of a table (e.g. 70%), severity is LOW."""
        plan_result = ExecutionPlanResult(
            query="SELECT * FROM audit_logs WHERE created_at > '2026-01-01'",
            is_select=True,
            analyze_executed=True,
            total_cost=5000.0,
            startup_cost=0.0,
            estimated_rows=70_000,
            actual_rows=70_000,
            has_sequential_scan=True,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="audit_logs",
                    filter="(created_at > '2026-01-01')",
                    rows_estimated=100_000,
                    rows_actual=70_000,
                    total_cost=5000.0,
                )
            ],
        )

        findings = detect_sequential_scans(
            plan_result=plan_result,
            table_row_counts={"audit_logs": 100_000},
            small_table_threshold=1_000,
        )

        assert len(findings) == 1
        # 70,000 / 100,000 = 0.70 (70% returned) -> LOW severity because seq scan is cost-effective
        assert findings[0].severity == FindingSeverity.LOW


# ==============================================================================
# 3. Database Persistence Tests
# ==============================================================================
class TestDetectorsDatabasePersistence:
    """Test saving MISSING_INDEX and SEQUENTIAL_SCAN findings into the findings table."""

    @pytest.mark.asyncio
    async def test_detect_and_persist_both_detectors(self):
        """Verify findings and recommendations records are created in the analyzer DB."""
        async with session_factory() as session:
            # 1. Create Project & AnalysisRun
            project = Project(id=str(uuid.uuid4()), name="Detector Persistence Project")
            session.add(project)
            await session.flush()

            run = AnalysisRun(id=str(uuid.uuid4()), project_id=project.id, status=AnalysisStatus.RUNNING)
            session.add(run)
            await session.commit()

            plan_result = ExecutionPlanResult(
                query="SELECT * FROM users WHERE email = 'test@example.com'",
                is_select=True,
                analyze_executed=True,
                total_cost=80000.0,
                startup_cost=0.0,
                estimated_rows=1,
                actual_rows=1,
                has_sequential_scan=True,
                scans=[
                    ScanNodeInfo(
                        node_type="Seq Scan",
                        relation_name="users",
                        filter="(email = 'test@example.com')",
                        rows_estimated=1_000_000,
                        rows_actual=1,
                        total_cost=80000.0,
                    )
                ],
            )

            # 2. Persist Missing Index finding
            metadata = {
                "users": {
                    "row_count": 1_000_000,
                    "indexes": [{"indexname": "users_pkey", "indexdef": "CREATE UNIQUE INDEX users_pkey ON users (id)"}],
                }
            }
            idx_findings = await detect_and_persist_missing_indexes(
                db=session,
                analysis_run_id=run.id,
                plan_result=plan_result,
                table_metadata=metadata,
                auto_commit=True,
            )
            assert len(idx_findings) == 1
            assert idx_findings[0].type == FindingType.MISSING_INDEX
            assert idx_findings[0].severity == FindingSeverity.HIGH

            # 3. Persist Sequential Scan finding
            seq_findings = await detect_and_persist_sequential_scans(
                db=session,
                analysis_run_id=run.id,
                plan_result=plan_result,
                table_row_counts={"users": 1_000_000},
                auto_commit=True,
            )
            assert len(seq_findings) == 1
            assert seq_findings[0].type == FindingType.SEQUENTIAL_SCAN
            assert seq_findings[0].severity == FindingSeverity.HIGH

            # 4. Verify in database
            db_findings = (
                await session.execute(
                    select(Finding).where(Finding.analysis_run_id == run.id)
                )
            ).scalars().all()
            assert len(db_findings) == 2
            finding_types = {f.type for f in db_findings}
            assert finding_types == {FindingType.MISSING_INDEX, FindingType.SEQUENTIAL_SCAN}

            # 5. Verify recommendations
            db_recs = (
                await session.execute(
                    select(Recommendation).where(Recommendation.finding_id.in_([f.id for f in db_findings]))
                )
            ).scalars().all()
            assert len(db_recs) == 2
