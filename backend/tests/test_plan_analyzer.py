"""Tests for PostgreSQL Execution Plan Analyzer (plan_analyzer.py)."""

from unittest.mock import AsyncMock, MagicMock
import pytest

from app.analyzer.plan_analyzer import (
    BufferStats,
    ExecutionPlanResult,
    explain_query_connection,
    is_safe_select_query,
    parse_execution_plan,
)


# ==============================================================================
# 1. SQL Statement Safety Classification Tests
# ==============================================================================
class TestSqlSafetyClassification:
    """Test is_safe_select_query AST classification for read-only vs mutating SQL."""

    def test_safe_select_statements(self):
        """Verify standard read-only SELECT queries are classified as safe."""
        safe_queries = [
            "SELECT * FROM users",
            "SELECT id, email FROM users WHERE id = 10",
            "SELECT COUNT(*) FROM orders WHERE status = 'COMPLETED'",
            "WITH active_users AS (SELECT * FROM users WHERE is_active = true) SELECT * FROM active_users",
            "(SELECT id FROM users_2025) UNION ALL (SELECT id FROM users_2026)",
            "SELECT u.name, o.total FROM users u JOIN orders o ON u.id = o.user_id WHERE u.created_at > '2026-01-01'",
        ]
        for query in safe_queries:
            is_safe, reason = is_safe_select_query(query)
            assert is_safe is True, f"Expected safe for '{query}', got: {reason}"

    def test_dml_mutation_statements_rejected(self):
        """Verify INSERT, UPDATE, DELETE, and MERGE statements are strictly classified as unsafe."""
        unsafe_dml = [
            "INSERT INTO users (name, email) VALUES ('Alice', 'alice@test.com')",
            "UPDATE users SET email = 'bob@test.com' WHERE id = 1",
            "DELETE FROM users WHERE id = 1",
            "MERGE INTO target t USING source s ON t.id = s.id WHEN MATCHED THEN UPDATE SET v = s.v",
        ]
        for query in unsafe_dml:
            is_safe, reason = is_safe_select_query(query)
            assert is_safe is False, f"Expected unsafe for '{query}'"
            assert "Non-SELECT" in reason or "cannot be safely analyzed" in reason

    def test_ddl_and_admin_statements_rejected(self):
        """Verify schema-modifying DDL and administrative commands are rejected."""
        unsafe_ddl = [
            "DROP TABLE users",
            "ALTER TABLE users ADD COLUMN is_banned BOOLEAN",
            "TRUNCATE TABLE audit_logs",
            "CREATE INDEX idx_users_email ON users(email)",
        ]
        for query in unsafe_ddl:
            is_safe, _ = is_safe_select_query(query)
            assert is_safe is False, f"Expected unsafe for '{query}'"

    def test_select_into_rejected(self):
        """Verify SELECT ... INTO is rejected because it creates and modifies database tables."""
        query = "SELECT * INTO users_backup FROM users"
        is_safe, reason = is_safe_select_query(query)
        assert is_safe is False
        assert "SELECT ... INTO" in reason

    def test_row_locking_select_rejected(self):
        """Verify SELECT queries with FOR UPDATE or FOR SHARE row-locking clauses are rejected."""
        locking_queries = [
            "SELECT * FROM accounts WHERE id = 1 FOR UPDATE",
            "SELECT * FROM accounts WHERE id = 1 FOR SHARE",
            "SELECT * FROM accounts WHERE id = 1 FOR NO KEY UPDATE",
            "SELECT * FROM accounts WHERE id = 1 FOR KEY SHARE",
        ]
        for query in locking_queries:
            is_safe, reason = is_safe_select_query(query)
            assert is_safe is False, f"Expected unsafe for locking query '{query}'"
            assert "FOR UPDATE" in reason or "row locks" in reason

    def test_multiple_statements_rejected(self):
        """Verify SQL injection or chained statements separated by semicolons are rejected."""
        multi_sql = "SELECT * FROM users; DROP TABLE orders;"
        is_safe, reason = is_safe_select_query(multi_sql)
        assert is_safe is False
        assert "Multiple SQL statements" in reason

    def test_empty_or_invalid_sql(self):
        """Verify empty or unparseable queries fail safely."""
        assert is_safe_select_query("")[0] is False
        assert is_safe_select_query("   ")[0] is False
        assert is_safe_select_query("NOT VALID SQL STATEMENT !!!")[0] is False


# ==============================================================================
# 2. Execution Plan Parser Tests
# ==============================================================================
class TestExecutionPlanParser:
    """Test parsing PostgreSQL EXPLAIN (FORMAT JSON) structures into ExecutionPlanResult."""

    def test_parse_sequential_scan_plan(self):
        """Verify parsing a simple Seq Scan plan."""
        plan_json = [
            {
                "Plan": {
                    "Node Type": "Seq Scan",
                    "Relation Name": "large_table",
                    "Alias": "large_table",
                    "Startup Cost": 0.0,
                    "Total Cost": 450.50,
                    "Plan Rows": 10000,
                    "Plan Width": 32,
                    "Actual Startup Time": 0.015,
                    "Actual Total Time": 12.35,
                    "Actual Rows": 9500,
                    "Actual Loops": 1,
                    "Filter": "(status = 'PENDING')",
                    "Rows Removed by Filter": 500,
                },
                "Planning Time": 0.085,
                "Execution Time": 12.80,
            }
        ]

        result: ExecutionPlanResult = parse_execution_plan(
            plan_output=plan_json,
            query="SELECT * FROM large_table WHERE status = 'PENDING'",
            is_select=True,
            analyze_executed=True,
        )

        assert result.is_select is True
        assert result.analyze_executed is True
        assert result.planning_time_ms == 0.085
        assert result.execution_time_ms == 12.80
        assert result.total_cost == 450.50
        assert result.startup_cost == 0.0
        assert result.estimated_rows == 10000
        assert result.actual_rows == 9500
        assert result.estimation_discrepancy_ratio == 0.95
        assert result.has_sequential_scan is True
        assert result.scan_types == ["Seq Scan"]
        assert len(result.scans) == 1
        assert result.scans[0].relation_name == "large_table"
        assert result.scans[0].filter == "(status = 'PENDING')"

    def test_parse_index_scan_plan_without_analyze(self):
        """Verify parsing a plain EXPLAIN (without ANALYZE) where actual metrics are absent."""
        plan_json = [
            {
                "Plan": {
                    "Node Type": "Index Scan",
                    "Scan Direction": "Forward",
                    "Index Name": "idx_users_id",
                    "Relation Name": "users",
                    "Alias": "u",
                    "Startup Cost": 0.29,
                    "Total Cost": 8.31,
                    "Plan Rows": 1,
                    "Plan Width": 64,
                    "Index Cond": "(id = 42)",
                },
                "Planning Time": 0.12,
            }
        ]

        result = parse_execution_plan(
            plan_output=plan_json,
            query="SELECT * FROM users WHERE id = 42",
            is_select=True,
            analyze_executed=False,
            warning_notes=["Plain EXPLAIN executed"],
        )

        assert result.analyze_executed is False
        assert result.planning_time_ms == 0.12
        assert result.execution_time_ms is None
        assert result.actual_rows is None
        assert result.estimation_discrepancy_ratio is None
        assert result.total_cost == 8.31
        assert result.has_sequential_scan is False
        assert result.scan_types == ["Index Scan"]
        assert result.scans[0].index_name == "idx_users_id"
        assert len(result.warning_notes) == 1

    def test_parse_complex_plan_with_joins_sorts_aggs_and_buffers(self):
        """Verify parsing a complex plan with nested joins, sorts, aggregates, and buffer stats."""
        complex_plan = [
            {
                "Plan": {
                    "Node Type": "Aggregate",
                    "Strategy": "Sorted",
                    "Startup Cost": 85.00,
                    "Total Cost": 120.50,
                    "Plan Rows": 50,
                    "Actual Rows": 48,
                    "Plans": [
                        {
                            "Node Type": "Sort",
                            "Sort Key": ["u.department_id"],
                            "Startup Cost": 75.00,
                            "Total Cost": 80.00,
                            "Plan Rows": 150,
                            "Actual Rows": 150,
                            "Plans": [
                                {
                                    "Node Type": "Hash Join",
                                    "Join Type": "Inner",
                                    "Hash Cond": "(e.department_id = d.id)",
                                    "Startup Cost": 15.00,
                                    "Total Cost": 65.00,
                                    "Plan Rows": 150,
                                    "Actual Rows": 150,
                                    "Shared Hit Blocks": 20,
                                    "Shared Read Blocks": 5,
                                    "Plans": [
                                        {
                                            "Node Type": "Seq Scan",
                                            "Relation Name": "employees",
                                            "Plan Rows": 150,
                                            "Actual Rows": 150,
                                            "Total Cost": 25.00,
                                            "Shared Hit Blocks": 12,
                                            "Shared Read Blocks": 5,
                                        },
                                        {
                                            "Node Type": "Hash",
                                            "Plans": [
                                                {
                                                    "Node Type": "Index Scan",
                                                    "Relation Name": "departments",
                                                    "Index Name": "departments_pkey",
                                                    "Plan Rows": 10,
                                                    "Actual Rows": 10,
                                                    "Total Cost": 5.00,
                                                    "Shared Hit Blocks": 8,
                                                    "Shared Read Blocks": 0,
                                                }
                                            ],
                                        },
                                    ],
                                }
                            ],
                        }
                    ],
                },
                "Planning Time": 0.450,
                "Execution Time": 3.250,
            }
        ]

        result = parse_execution_plan(
            plan_output=complex_plan,
            query="SELECT department_id, COUNT(*) FROM employees JOIN departments ON ... GROUP BY ...",
            is_select=True,
            analyze_executed=True,
        )

        # Basic metrics
        assert result.planning_time_ms == 0.450
        assert result.execution_time_ms == 3.250
        assert result.total_cost == 120.50

        # Scans
        assert len(result.scans) == 2
        scan_types = {s.node_type for s in result.scans}
        assert scan_types == {"Seq Scan", "Index Scan"}
        assert result.has_sequential_scan is True

        # Joins
        assert len(result.joins) == 1
        assert result.joins[0].join_type == "Hash Join"
        assert result.joins[0].condition == "(e.department_id = d.id)"

        # Sorts
        assert len(result.sort_operations) == 1
        assert result.sort_operations[0].operation_type == "Sort"
        assert "u.department_id" in result.sort_operations[0].details

        # Aggregates
        assert len(result.aggregate_operations) == 1
        assert result.aggregate_operations[0].details == "Sorted"

        # Buffer Stats
        assert result.buffers is not None
        assert result.buffers.shared_hit_blocks == 40  # 20 + 12 + 8
        assert result.buffers.shared_read_blocks == 10  # 5 + 5
        assert result.buffers.cache_hit_ratio == 0.8  # 40 / (40 + 10)


# ==============================================================================
# 3. Target Database Connection Execution & Safety Tests
# ==============================================================================
class TestExplainQueryConnection:
    """Test explain_query_connection behavior, timeouts, read-only mode, and safety downgrades."""

    @pytest.mark.asyncio
    async def test_select_with_allow_analyze_executes_analyze(self):
        """Verify safe SELECT with allow_analyze=True executes EXPLAIN (FORMAT JSON, ANALYZE, BUFFERS)."""
        mock_conn = MagicMock()
        mock_conn.execute = AsyncMock()
        mock_tr = MagicMock()
        mock_tr.start = AsyncMock()
        mock_tr.rollback = AsyncMock()
        mock_conn.transaction.return_value = mock_tr

        sample_json = [
            {
                "Plan": {
                    "Node Type": "Seq Scan",
                    "Relation Name": "items",
                    "Total Cost": 10.0,
                    "Plan Rows": 5,
                    "Actual Rows": 5,
                },
                "Planning Time": 0.1,
                "Execution Time": 0.2,
            }
        ]
        mock_conn.fetchval = AsyncMock(return_value=sample_json)

        result = await explain_query_connection(
            conn=mock_conn,
            query="SELECT * FROM items WHERE price > 100",
            allow_analyze=True,
            timeout_seconds=3.0,
            enforce_read_only=True,
        )

        # 1. Statement timeout set to 3000ms
        mock_conn.execute.assert_any_call("SET statement_timeout = 3000;")
        # 2. Read-only enforced
        mock_conn.execute.assert_any_call("SET default_transaction_read_only = on;")
        # 3. EXPLAIN ANALYZE command executed
        executed_cmd = mock_conn.fetchval.call_args[0][0]
        assert "EXPLAIN (FORMAT JSON, ANALYZE, BUFFERS)" in executed_cmd
        assert "SELECT * FROM items WHERE price > 100" in executed_cmd
        # 4. Transaction rolled back
        mock_tr.rollback.assert_awaited_once()

        assert result.analyze_executed is True
        assert result.is_select is True

    @pytest.mark.asyncio
    async def test_select_without_allow_analyze_downgrades_to_plain_explain(self):
        """Verify that when allow_analyze=False (default), ANALYZE is not executed."""
        mock_conn = MagicMock()
        mock_conn.execute = AsyncMock()
        mock_tr = MagicMock()
        mock_tr.start = AsyncMock()
        mock_tr.rollback = AsyncMock()
        mock_conn.transaction.return_value = mock_tr

        sample_json = [
            {
                "Plan": {
                    "Node Type": "Index Scan",
                    "Relation Name": "items",
                    "Total Cost": 5.0,
                    "Plan Rows": 1,
                },
                "Planning Time": 0.1,
            }
        ]
        mock_conn.fetchval = AsyncMock(return_value=sample_json)

        result = await explain_query_connection(
            conn=mock_conn,
            query="SELECT * FROM items WHERE id = 1",
            allow_analyze=False,  # Explicitly False
        )

        executed_cmd = mock_conn.fetchval.call_args[0][0]
        # Must NOT contain ANALYZE
        assert "EXPLAIN (FORMAT JSON) SELECT * FROM items WHERE id = 1" == executed_cmd
        assert "ANALYZE" not in executed_cmd
        assert result.analyze_executed is False
        assert any("allow_analyze is False" in note for note in result.warning_notes)

    @pytest.mark.asyncio
    async def test_mutation_downgrades_to_plain_explain_even_if_allow_analyze_is_true(self):
        """CRITICAL SECURITY TEST: An UPDATE/DELETE statement must NEVER run EXPLAIN ANALYZE."""
        mock_conn = MagicMock()
        mock_conn.execute = AsyncMock()
        mock_tr = MagicMock()
        mock_tr.start = AsyncMock()
        mock_tr.rollback = AsyncMock()
        mock_conn.transaction.return_value = mock_tr

        sample_json = [
            {
                "Plan": {
                    "Node Type": "ModifyTable",
                    "Operation": "Delete",
                    "Relation Name": "users",
                    "Total Cost": 15.0,
                    "Plan Rows": 1,
                },
                "Planning Time": 0.05,
            }
        ]
        mock_conn.fetchval = AsyncMock(return_value=sample_json)

        # Caller foolishly requested allow_analyze=True on a DELETE statement
        result = await explain_query_connection(
            conn=mock_conn,
            query="DELETE FROM users WHERE id = 5",
            allow_analyze=True,  # Requested True
        )

        executed_cmd = mock_conn.fetchval.call_args[0][0]
        # Must be downgraded to plain EXPLAIN to avoid executing the DELETE!
        assert "ANALYZE" not in executed_cmd
        assert "EXPLAIN (FORMAT JSON) DELETE FROM users WHERE id = 5" == executed_cmd
        assert result.analyze_executed is False
        assert result.is_select is False
        assert any("classified as non-SELECT" in note for note in result.warning_notes)
