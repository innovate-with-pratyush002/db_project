"""Tests for AST-based SQL Query Analyzer & Normalization Engine."""

import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.analyzer.query_analyzer import (
    QueryAnalysisSummary,
    QueryExecutionItem,
    analyze_queries,
    group_queries,
    normalize_query,
    to_utc_datetime,
)
from app.database.models import AnalysisRun, AnalysisStatus, Project, Query, QueryExecution
from tests.conftest import test_db_sessionmaker as session_factory




# ==============================================================================
# 1. Real-World SQL Normalization Tests (AST Parsing)
# ==============================================================================
class TestQueryNormalization:
    """Test AST normalization across diverse real-world SQL patterns."""

    def test_integer_literal_normalization(self):
        """Verify integers in WHERE clauses are normalized to '?'."""
        q1 = "SELECT * FROM users WHERE id = 1"
        q2 = "SELECT * FROM users WHERE id = 9999"
        assert normalize_query(q1) == "SELECT * FROM users WHERE id = ?"
        assert normalize_query(q1) == normalize_query(q2)

    def test_string_literal_normalization(self):
        """Verify string literals (emails, names, uuids) normalize to '?'."""
        q1 = "SELECT id, email FROM users WHERE email = 'alice@example.com'"
        q2 = "SELECT id, email FROM users WHERE email = 'bob@corp.internal'"
        assert normalize_query(q1) == "SELECT id, email FROM users WHERE email = ?"
        assert normalize_query(q1) == normalize_query(q2)

    def test_mixed_filters_floats_and_booleans(self):
        """Verify queries with multiple condition types normalize to identical patterns."""
        q1 = "SELECT * FROM orders WHERE total_price > 125.50 AND is_shipped = TRUE"
        q2 = "SELECT * FROM orders WHERE total_price > 42.00 AND is_shipped = FALSE"
        assert normalize_query(q1) == "SELECT * FROM orders WHERE total_price > ? AND is_shipped = ?"
        assert normalize_query(q1) == normalize_query(q2)

    def test_in_clause_normalization(self):
        """Verify IN clauses with different literal lists collapse to the same pattern."""
        q1 = "SELECT * FROM products WHERE category_id IN (1, 2, 3)"
        q2 = "SELECT * FROM products WHERE category_id IN (10, 20)"
        q3 = "SELECT * FROM products WHERE category_id IN (99)"
        assert normalize_query(q1) == "SELECT * FROM products WHERE category_id IN (?)"
        assert normalize_query(q1) == normalize_query(q2)
        assert normalize_query(q2) == normalize_query(q3)

    def test_subquery_in_clause_preserved(self):
        """Verify IN clause with subquery is not collapsed into a single scalar placeholder."""
        q1 = "SELECT * FROM orders WHERE user_id IN (SELECT id FROM users WHERE status = 'ACTIVE')"
        q2 = "SELECT * FROM orders WHERE user_id IN (SELECT id FROM users WHERE status = 'BANNED')"
        expected = "SELECT * FROM orders WHERE user_id IN (SELECT id FROM users WHERE status = ?)"
        assert normalize_query(q1) == expected
        assert normalize_query(q1) == normalize_query(q2)

    def test_complex_multi_table_join(self):
        """Verify multi-table JOINs with ON and WHERE conditions normalize properly."""
        q1 = (
            "SELECT u.name, o.id, p.title "
            "FROM users u "
            "INNER JOIN orders o ON u.id = o.user_id "
            "LEFT JOIN products p ON o.product_id = p.id "
            "WHERE u.role = 'ADMIN' AND o.amount > 500.00 "
            "ORDER BY o.created_at DESC"
        )
        q2 = (
            "SELECT u.name, o.id, p.title "
            "FROM users u "
            "INNER JOIN orders o ON u.id = o.user_id "
            "LEFT JOIN products p ON o.product_id = p.id "
            "WHERE u.role = 'CUSTOMER' AND o.amount > 10.00 "
            "ORDER BY o.created_at DESC"
        )
        assert normalize_query(q1) == normalize_query(q2)

    def test_insert_statements(self):
        """Verify INSERT statements with differing VALUES collapse to same pattern."""
        q1 = "INSERT INTO users (username, email, age) VALUES ('alice', 'alice@test.com', 28)"
        q2 = "INSERT INTO users (username, email, age) VALUES ('bob', 'bob@test.com', 35)"
        assert normalize_query(q1) == "INSERT INTO users (username, email, age) VALUES (?, ?, ?)"
        assert normalize_query(q1) == normalize_query(q2)

    def test_update_statements(self):
        """Verify UPDATE statements with varied assignments and WHERE clauses normalize."""
        q1 = "UPDATE accounts SET balance = balance + 100.0, updated_at = '2026-01-01' WHERE id = 5"
        q2 = "UPDATE accounts SET balance = balance + 250.0, updated_at = '2026-05-15' WHERE id = 12"
        assert normalize_query(q1) == "UPDATE accounts SET balance = balance + ?, updated_at = ? WHERE id = ?"
        assert normalize_query(q1) == normalize_query(q2)

    def test_delete_statements(self):
        """Verify DELETE statements normalize properly."""
        q1 = "DELETE FROM audit_logs WHERE created_at < '2025-01-01 00:00:00' AND severity = 'DEBUG'"
        q2 = "DELETE FROM audit_logs WHERE created_at < '2025-06-01 00:00:00' AND severity = 'INFO'"
        assert normalize_query(q1) == "DELETE FROM audit_logs WHERE created_at < ? AND severity = ?"
        assert normalize_query(q1) == normalize_query(q2)

    def test_strip_sql_comments_and_normalize_whitespace(self):
        """Verify inline and block comments (e.g. sqlcommenter) are stripped."""
        q_raw = "/* framework:fastapi,route:/users */ SELECT * FROM users -- inline note\n WHERE id = 42;"
        q_clean = "SELECT * FROM users WHERE id = 99"
        assert normalize_query(q_raw) == "SELECT * FROM users WHERE id = ?"
        assert normalize_query(q_raw) == normalize_query(q_clean)

    def test_pre_parameterized_queries(self):
        """Verify queries with existing placeholders ($1, :id, %s) normalize uniformly."""
        q_pg = "SELECT * FROM users WHERE id = $1"
        q_named = "SELECT * FROM users WHERE id = :id"
        q_pyformat = "SELECT * FROM users WHERE id = %s"
        q_qmark = "SELECT * FROM users WHERE id = ?"
        q_literal = "SELECT * FROM users WHERE id = 10"

        norm_pg = normalize_query(q_pg)
        norm_named = normalize_query(q_named)
        norm_pyformat = normalize_query(q_pyformat)
        norm_qmark = normalize_query(q_qmark)
        norm_literal = normalize_query(q_literal)

        assert norm_pg == "SELECT * FROM users WHERE id = ?"
        assert norm_named == "SELECT * FROM users WHERE id = ?"
        assert norm_pyformat == "SELECT * FROM users WHERE id = ?"
        assert norm_qmark == "SELECT * FROM users WHERE id = ?"
        assert norm_literal == "SELECT * FROM users WHERE id = ?"

    def test_normalization_idempotency(self):
        """Verify that normalizing an already-normalized query produces the identical pattern."""
        q = "SELECT id, name FROM users WHERE age > 21 AND active = true ORDER BY name LIMIT 10"
        normalized = normalize_query(q)
        assert normalize_query(normalized) == normalized

    def test_empty_and_whitespace_queries(self):
        """Verify empty strings or whitespace queries return empty string without error."""
        assert normalize_query("") == ""
        assert normalize_query("   ") == ""
        assert normalize_query(None) == ""

    def test_malformed_sql_fallback(self):
        """Verify non-standard or malformed SQL degrades gracefully via parser fallback without crashing."""
        malformed = "NON_STANDARD_COMMAND 123 'string_value';"
        result = normalize_query(malformed)
        # Should not raise exception and should replace literals
        assert "?" in result or "NON_STANDARD_COMMAND" in result


# ==============================================================================
# 2. Query Grouping & Aggregation Tests
# ==============================================================================
class TestQueryGrouping:
    """Test group_queries clustering and statistical metric computations."""

    def test_group_queries_aggregates_metrics_correctly(self):
        """Verify grouping multiple queries calculates execution count, times, and timestamps."""
        t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        t1 = t0 + timedelta(seconds=10)
        t2 = t0 + timedelta(seconds=20)

        raw_telemetry = [
            # Pattern 1: User lookup by ID (3 executions)
            {"raw_sql": "SELECT * FROM users WHERE id = 1", "execution_time_ms": 10.0, "timestamp": t0},
            {"raw_sql": "SELECT * FROM users WHERE id = 2", "execution_time_ms": 20.0, "timestamp": t1},
            {"raw_sql": "SELECT * FROM users WHERE id = 3", "execution_time_ms": 30.0, "timestamp": t2},
            # Pattern 2: Orders by status (2 executions)
            {"raw_sql": "SELECT * FROM orders WHERE status = 'PENDING'", "execution_time_ms": 50.0, "timestamp": t0},
            {"raw_sql": "SELECT * FROM orders WHERE status = 'SHIPPED'", "execution_time_ms": 70.0, "timestamp": t1},
        ]

        groups = group_queries(raw_telemetry)
        assert len(groups) == 2

        user_pattern = "SELECT * FROM users WHERE id = ?"
        orders_pattern = "SELECT * FROM orders WHERE status = ?"

        assert user_pattern in groups
        assert orders_pattern in groups

        # Validate Pattern 1 stats
        user_stats = groups[user_pattern]
        assert user_stats.execution_count == 3
        assert user_stats.total_execution_time_ms == 60.0
        assert user_stats.avg_execution_time_ms == 20.0
        assert user_stats.min_execution_time_ms == 10.0
        assert user_stats.max_execution_time_ms == 30.0
        assert user_stats.first_seen == t0
        assert user_stats.last_seen == t2
        assert user_stats.raw_example == "SELECT * FROM users WHERE id = 1"
        assert len(user_stats.executions) == 3

        # Validate Pattern 2 stats
        orders_stats = groups[orders_pattern]
        assert orders_stats.execution_count == 2
        assert orders_stats.total_execution_time_ms == 120.0
        assert orders_stats.avg_execution_time_ms == 60.0
        assert orders_stats.min_execution_time_ms == 50.0
        assert orders_stats.max_execution_time_ms == 70.0
        assert orders_stats.first_seen == t0
        assert orders_stats.last_seen == t1


# ==============================================================================
# 3. Database Persistence & Async Service Function Tests
# ==============================================================================
class TestAnalyzeQueriesService:
    """Test analyze_queries async service function within the context of an analysis_run."""

    @pytest.mark.asyncio
    async def test_analyze_queries_persists_to_database(self):
        """Verify queries and query_executions records are properly persisted in DB."""
        async with session_factory() as session:
            # 1. Setup Project & AnalysisRun
            project = Project(
                id=str(uuid.uuid4()),
                name="Test Project",
                api_key_hash="test_hash",
            )
            session.add(project)
            await session.flush()

            run = AnalysisRun(
                id=str(uuid.uuid4()),
                project_id=project.id,
                status=AnalysisStatus.RUNNING,
                total_queries_analyzed=0,
            )
            session.add(run)
            await session.commit()

            # 2. Execute analyze_queries with batch
            telemetry_batch = [
                {
                    "raw_sql": "SELECT * FROM users WHERE id = 10",
                    "execution_time_ms": 5.5,
                    "call_location_file": "app/services/users.py",
                    "call_location_line": 42,
                    "transaction_id": "tx-1",
                },
                {
                    "raw_sql": "SELECT * FROM users WHERE id = 20",
                    "execution_time_ms": 15.5,
                    "call_location_file": "app/services/users.py",
                    "call_location_line": 42,
                    "transaction_id": "tx-1",
                },
                {
                    "raw_sql": "SELECT count(*) FROM orders WHERE total > 100",
                    "execution_time_ms": 25.0,
                    "call_location_file": "app/services/orders.py",
                    "call_location_line": 105,
                    "transaction_id": None,
                },
            ]

            summary: QueryAnalysisSummary = await analyze_queries(
                db=session,
                project_id=project.id,
                analysis_run_id=run.id,
                captured_queries=telemetry_batch,
                auto_commit=True,
            )

            # 3. Verify returned summary
            assert summary.analysis_run_id == run.id
            assert summary.project_id == project.id
            assert summary.total_queries_analyzed == 3
            assert summary.unique_patterns_count == 2
            assert summary.total_execution_time_ms == 46.0
            assert summary.min_execution_time_ms == 5.5
            assert summary.max_execution_time_ms == 25.0
            assert summary.most_frequent_pattern == "SELECT * FROM users WHERE id = ?"
            assert len(summary.pattern_groups) == 2

            # 4. Verify DB table `queries`
            queries_stmt = select(Query).where(Query.project_id == project.id)
            queries_res = await session.execute(queries_stmt)
            saved_queries = queries_res.scalars().all()
            assert len(saved_queries) == 2

            patterns = {q.normalized_pattern for q in saved_queries}
            assert "SELECT * FROM users WHERE id = ?" in patterns

            # 5. Verify DB table `query_executions`
            exec_stmt = select(QueryExecution).where(QueryExecution.analysis_run_id == run.id)
            exec_res = await session.execute(exec_stmt)
            saved_executions = exec_res.scalars().all()
            assert len(saved_executions) == 3

            # Verify call location and execution times were saved
            files = {e.call_location_file for e in saved_executions}
            assert "app/services/users.py" in files
            assert "app/services/orders.py" in files

            # 6. Verify AnalysisRun was updated
            updated_run = await session.get(AnalysisRun, run.id)
            assert updated_run.total_queries_analyzed == 3

    @pytest.mark.asyncio
    async def test_subsequent_runs_reuse_existing_query_records(self):
        """Verify that identical patterns across different runs reuse the Query record and update last_seen."""
        async with session_factory() as session:
            # 1. Setup Project & AnalysisRun 1
            project = Project(id=str(uuid.uuid4()), name="Project Reuse Test")
            session.add(project)
            await session.flush()

            run1 = AnalysisRun(id=str(uuid.uuid4()), project_id=project.id, status=AnalysisStatus.COMPLETED)
            run2 = AnalysisRun(id=str(uuid.uuid4()), project_id=project.id, status=AnalysisStatus.RUNNING)
            session.add_all([run1, run2])
            await session.commit()

            t1 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
            t2 = datetime(2026, 1, 2, 10, 0, 0, tzinfo=timezone.utc)

            # Run 1 execution
            batch1 = [{"raw_sql": "SELECT * FROM items WHERE id = 1", "execution_time_ms": 2.0, "timestamp": t1}]
            await analyze_queries(session, project.id, run1.id, batch1, auto_commit=True)

            # Query table check
            q_stmt = select(Query).where(Query.project_id == project.id)
            q1 = (await session.execute(q_stmt)).scalars().one()
            initial_query_id = q1.id
            assert to_utc_datetime(q1.first_seen) == t1
            assert to_utc_datetime(q1.last_seen) == t1

            # Run 2 execution with different ID literal (should reuse Query record)
            batch2 = [{"raw_sql": "SELECT * FROM items WHERE id = 99", "execution_time_ms": 3.5, "timestamp": t2}]
            await analyze_queries(session, project.id, run2.id, batch2, auto_commit=True)

            # Verify no duplicate Query record was created
            all_queries = (await session.execute(q_stmt)).scalars().all()
            assert len(all_queries) == 1
            assert all_queries[0].id == initial_query_id
            assert to_utc_datetime(all_queries[0].first_seen) == t1
            assert to_utc_datetime(all_queries[0].last_seen) == t2

            # Verify both executions exist and point to the same query_id
            execs_stmt = select(QueryExecution).where(QueryExecution.query_id == initial_query_id)
            all_execs = (await session.execute(execs_stmt)).scalars().all()
            assert len(all_execs) == 2
            run_ids = {e.analysis_run_id for e in all_execs}
            assert run_ids == {run1.id, run2.id}

    @pytest.mark.asyncio
    async def test_invalid_analysis_run_raises_value_error(self):
        """Verify attempting to analyze queries for a non-existent run raises ValueError."""
        async with session_factory() as session:
            project = Project(id=str(uuid.uuid4()), name="P1")
            session.add(project)
            await session.commit()

            with pytest.raises(ValueError, match="not found"):
                await analyze_queries(
                    db=session,
                    project_id=project.id,
                    analysis_run_id="non-existent-run-id",
                    captured_queries=[{"raw_sql": "SELECT 1", "execution_time_ms": 1.0}],
                )

    @pytest.mark.asyncio
    async def test_mismatched_project_id_raises_value_error(self):
        """Verify analyzing queries with mismatched project_id raises ValueError."""
        async with session_factory() as session:
            project1 = Project(id=str(uuid.uuid4()), name="P1")
            project2 = Project(id=str(uuid.uuid4()), name="P2")
            session.add_all([project1, project2])
            await session.flush()

            run = AnalysisRun(id=str(uuid.uuid4()), project_id=project1.id)
            session.add(run)
            await session.commit()

            with pytest.raises(ValueError, match="belongs to project"):
                await analyze_queries(
                    db=session,
                    project_id=project2.id,  # Wrong project
                    analysis_run_id=run.id,
                    captured_queries=[{"raw_sql": "SELECT 1", "execution_time_ms": 1.0}],
                )


# ==============================================================================
# 4. HTTP API Ingest Integration Tests
# ==============================================================================
class TestIngestEndpointIntegration:
    """Test HTTP ingest endpoint /api/v1/queries/ingest with analysis_run_id."""

    @pytest.mark.asyncio
    async def test_api_ingest_with_analysis_run(self, async_client):
        """Verify POST /queries/ingest triggers analyze_queries and persists telemetry."""
        # 1. Create project via API to get valid API key
        proj_res = await async_client.post(
            "/api/v1/projects",
            json={"name": "Ingest Analyze Project"}
        )
        assert proj_res.status_code == 201
        proj_data = proj_res.json()
        api_key = proj_data["api_key"]
        project_id = proj_data["id"]

        # 2. Create an AnalysisRun in database
        async with session_factory() as session:
            run = AnalysisRun(
                id=str(uuid.uuid4()),
                project_id=project_id,
                status=AnalysisStatus.RUNNING,
                total_queries_analyzed=0,
            )
            session.add(run)
            await session.commit()
            run_id = run.id

        # 3. Post telemetry batch with analysis_run_id
        batch_payload = {
            "analysis_run_id": run_id,
            "queries": [
                {
                    "raw_sql": "SELECT * FROM products WHERE price < 50",
                    "execution_time_ms": 12.3,
                    "call_location_file": "app/products.py",
                    "call_location_line": 15,
                },
                {
                    "raw_sql": "SELECT * FROM products WHERE price < 150",
                    "execution_time_ms": 18.7,
                    "call_location_file": "app/products.py",
                    "call_location_line": 15,
                },
            ],
        }
        res = await async_client.post(
            "/api/v1/queries/ingest",
            json=batch_payload,
            headers={"X-API-Key": api_key},
        )
        assert res.status_code == 202
        body = res.json()
        assert body["status"] == "analyzed"
        assert body["total_queries_analyzed"] == 2
        assert body["unique_patterns_count"] == 1
        assert body["pattern_groups"][0]["normalized_pattern"] == "SELECT * FROM products WHERE price < ?"
        assert body["pattern_groups"][0]["execution_count"] == 2


