"""Tests for Transaction Analyzer and Lock Risk (Deadlock Risk) Detectors."""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select

from app.analyzer.transaction_analyzer import (
    TransactionSummary,
    analyze_and_persist_transactions,
    analyze_transactions,
    calculate_long_transaction_severity,
)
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
from app.detectors.lock_risk import (
    DeadlockRiskEvidence,
    LockWaitInfo,
    detect_and_persist_deadlock_risks,
    detect_deadlock_risk_from_history,
    extract_tables_from_sql,
    is_mutation_query,
    query_live_lock_waits,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. Transaction Analyzer Unit Tests
# ==============================================================================
class TestTransactionAnalyzer:
    """Test grouping of executions by transaction_id and LONG_TRANSACTION detection."""

    def test_duration_threshold_detection(self):
        """Verify transaction exceeding duration threshold (>1.0s) triggers LONG_TRANSACTION."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        executions = [
            {
                "raw_sql": "SELECT * FROM users WHERE id = 1",
                "execution_time_ms": 100.0,
                "timestamp": t0,
                "transaction_id": "tx-long-dur",
                "call_location_file": "app/services/user.py",
                "call_location_line": 25,
            },
            {
                "raw_sql": "UPDATE profiles SET bio = 'test' WHERE user_id = 1",
                "execution_time_ms": 50.0,
                "timestamp": t0 + timedelta(seconds=1.5),  # 1.5s later
                "transaction_id": "tx-long-dur",
                "call_location_file": "app/services/user.py",
                "call_location_line": 32,
            },
        ]

        # Flagged with default duration_threshold = 1.0s
        summaries = analyze_transactions(executions, duration_threshold=1.0, only_long_transactions=True)
        assert len(summaries) == 1
        tx = summaries[0]
        assert tx.transaction_id == "tx-long-dur"
        assert tx.query_count == 2
        assert tx.duration_seconds >= 1.5
        assert tx.is_long_transaction is True
        assert tx.severity == FindingSeverity.LOW  # < 2.0s is LOW
        assert "exceeded threshold of 1.00s" in tx.risk_assessment
        assert len(tx.call_locations) == 2

    def test_query_count_threshold_detection(self):
        """Verify transaction with > 10 queries triggers LONG_TRANSACTION even if fast."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        # 12 queries, total wall clock ~ 120ms
        executions = [
            {
                "raw_sql": f"INSERT INTO audit_logs (id) VALUES ({i})",
                "execution_time_ms": 2.0,
                "timestamp": t0 + timedelta(milliseconds=i * 10),
                "transaction_id": "tx-many-queries",
            }
            for i in range(12)
        ]

        summaries = analyze_transactions(executions, query_count_threshold=10, only_long_transactions=True)
        assert len(summaries) == 1
        tx = summaries[0]
        assert tx.transaction_id == "tx-many-queries"
        assert tx.query_count == 12
        assert tx.is_long_transaction is True
        assert "query count (12) exceeded threshold of 10" in tx.risk_assessment

    def test_normal_short_transaction_not_flagged(self):
        """Verify quick transaction with few queries is not flagged as LONG_TRANSACTION."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
        executions = [
            {
                "raw_sql": "SELECT balance FROM accounts WHERE id = 1",
                "execution_time_ms": 5.0,
                "timestamp": t0,
                "transaction_id": "tx-normal",
            },
            {
                "raw_sql": "UPDATE accounts SET balance = balance - 50 WHERE id = 1",
                "execution_time_ms": 10.0,
                "timestamp": t0 + timedelta(milliseconds=20),
                "transaction_id": "tx-normal",
            },
        ]

        flagged = analyze_transactions(executions, only_long_transactions=True)
        assert len(flagged) == 0

        # When asking for all transactions
        all_tx = analyze_transactions(executions, only_long_transactions=False)
        assert len(all_tx) == 1
        assert all_tx[0].is_long_transaction is False

    def test_autocommit_null_transaction_ignored(self):
        """Verify executions without transaction_id are skipped."""
        executions = [
            {"raw_sql": "SELECT 1", "execution_time_ms": 1.0, "transaction_id": None},
            {"raw_sql": "SELECT 2", "execution_time_ms": 1.0, "transaction_id": ""},
        ]
        summaries = analyze_transactions(executions, only_long_transactions=False)
        assert len(summaries) == 0

    def test_severity_levels(self):
        """Verify severity levels based on duration and query count."""
        assert calculate_long_transaction_severity(duration_seconds=5.5, query_count=5) == FindingSeverity.HIGH
        assert calculate_long_transaction_severity(duration_seconds=0.5, query_count=55) == FindingSeverity.HIGH
        assert calculate_long_transaction_severity(duration_seconds=2.5, query_count=5) == FindingSeverity.MEDIUM
        assert calculate_long_transaction_severity(duration_seconds=0.5, query_count=22) == FindingSeverity.MEDIUM
        assert calculate_long_transaction_severity(duration_seconds=1.2, query_count=12) == FindingSeverity.LOW


# ==============================================================================
# 2. Lock Risk & Deadlock Detector Unit Tests
# ==============================================================================
class TestLockRiskDetector:
    """Test SQL table extraction, live lock queries, and historical lock order analysis."""

    def test_extract_tables_from_sql(self):
        """Verify AST extraction of accessed table names in order."""
        sql1 = "SELECT * FROM users u JOIN orders o ON u.id = o.user_id"
        assert extract_tables_from_sql(sql1) == ["users", "orders"]

        sql2 = "UPDATE accounts SET balance = 100 WHERE user_id = 5"
        assert extract_tables_from_sql(sql2) == ["accounts"]

        sql3 = "INSERT INTO order_items (order_id, item_id) VALUES (1, 2)"
        assert extract_tables_from_sql(sql3) == ["order_items"]

        # Duplicate table references should preserve first appearance
        sql4 = "SELECT * FROM users u1 JOIN users u2 ON u1.parent_id = u2.id"
        assert extract_tables_from_sql(sql4) == ["users"]

    def test_is_mutation_query(self):
        """Verify detection of mutating / exclusive lock queries."""
        assert is_mutation_query("UPDATE users SET name = 'Alice'") is True
        assert is_mutation_query("INSERT INTO users VALUES (1)") is True
        assert is_mutation_query("DELETE FROM users WHERE id = 1") is True
        assert is_mutation_query("SELECT * FROM users FOR UPDATE") is True
        assert is_mutation_query("SELECT * FROM users WHERE id = 1") is False

    def test_detect_opposite_lock_order_deadlock_risk(self):
        """Verify detection of inverted lock acquisition order between two transactions."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

        # Transaction A: users -> orders (mutations)
        # Transaction B: orders -> users (mutations)
        executions = [
            # Tx A
            {
                "transaction_id": "tx-checkout-A",
                "raw_sql": "UPDATE users SET points = points - 10 WHERE id = 1",
                "timestamp": t0,
                "call_location_file": "app/services/checkout.py",
                "call_location_line": 40,
            },
            {
                "transaction_id": "tx-checkout-A",
                "raw_sql": "UPDATE orders SET status = 'paid' WHERE id = 100",
                "timestamp": t0 + timedelta(milliseconds=10),
                "call_location_file": "app/services/checkout.py",
                "call_location_line": 55,
            },
            # Tx B
            {
                "transaction_id": "tx-refund-B",
                "raw_sql": "UPDATE orders SET status = 'refunded' WHERE id = 100",
                "timestamp": t0 + timedelta(milliseconds=20),
                "call_location_file": "app/services/refund.py",
                "call_location_line": 20,
            },
            {
                "transaction_id": "tx-refund-B",
                "raw_sql": "UPDATE users SET points = points + 10 WHERE id = 1",
                "timestamp": t0 + timedelta(milliseconds=30),
                "call_location_file": "app/services/refund.py",
                "call_location_line": 35,
            },
        ]

        findings = detect_deadlock_risk_from_history(executions)
        assert len(findings) == 1
        f = findings[0]

        # Verify transaction identities and resource order
        assert {f.transaction_a_id, f.transaction_b_id} == {"tx-checkout-A", "tx-refund-B"}
        assert {f.resource_x, f.resource_y} == {"users", "orders"}
        assert f.has_mutations is True
        assert f.severity == FindingSeverity.HIGH

        # CRITICAL SECTION 30 REQUIREMENT: Defensive phrasing check!
        # Must say "potential risk" / "pattern detected", NEVER "deadlock will occur" or "deadlock detected"
        risk_text = f.risk_assessment.lower()
        assert "potential risk" in risk_text
        assert "pattern detected" in risk_text
        assert "deadlock will occur" not in risk_text
        assert "deadlock detected" not in risk_text

        details = f.to_details_dict()
        conf_note = details["confidence_note"].lower()
        assert "potential risk" in conf_note
        assert "deadlock will occur" not in conf_note
        assert "deadlock detected" not in conf_note

    def test_consistent_lock_order_not_flagged(self):
        """Verify transactions accessing tables in consistent order are not flagged."""
        t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

        # Both transactions access users then orders
        executions = [
            # Tx 1: users -> orders
            {
                "transaction_id": "tx-1",
                "raw_sql": "UPDATE users SET active = true WHERE id = 1",
                "timestamp": t0,
            },
            {
                "transaction_id": "tx-1",
                "raw_sql": "UPDATE orders SET confirmed = true WHERE id = 1",
                "timestamp": t0 + timedelta(milliseconds=5),
            },
            # Tx 2: users -> orders
            {
                "transaction_id": "tx-2",
                "raw_sql": "UPDATE users SET last_login = now() WHERE id = 2",
                "timestamp": t0 + timedelta(milliseconds=10),
            },
            {
                "transaction_id": "tx-2",
                "raw_sql": "UPDATE orders SET processed = true WHERE id = 2",
                "timestamp": t0 + timedelta(milliseconds=15),
            },
        ]

        findings = detect_deadlock_risk_from_history(executions)
        assert len(findings) == 0

    @pytest.mark.asyncio
    async def test_query_live_lock_waits(self):
        """Verify live lock wait telemetry retrieval from target PostgreSQL catalog."""
        mock_conn = AsyncMock()
        mock_conn.fetch.return_value = [
            {
                "blocked_pid": 12345,
                "blocked_user": "app_user",
                "blocked_statement": "UPDATE accounts SET balance = 50 WHERE id = 1",
                "blocking_pid": 12340,
                "blocking_user": "app_user",
                "blocking_statement": "UPDATE accounts SET balance = 100 WHERE id = 1",
                "locktype": "relation",
                "waiting_lock_mode": "exclusive",
                "held_lock_mode": "exclusive",
                "blocked_query_start": datetime.now(timezone.utc),
                "blocking_query_start": datetime.now(timezone.utc),
            }
        ]

        waits = await query_live_lock_waits(mock_conn)
        assert len(waits) == 1
        w = waits[0]
        assert w.blocked_pid == 12345
        assert w.blocking_pid == 12340
        assert w.waiting_lock_mode == "exclusive"


# ==============================================================================
# 3. Database Persistence Tests
# ==============================================================================
class TestDatabasePersistence:
    """Verify persisting findings and recommendations into database."""

    @pytest.mark.asyncio
    async def test_persist_long_transaction(self):
        """Verify LONG_TRANSACTION finding and recommendation are saved."""
        run_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())
        q_id = str(uuid.uuid4())

        async with session_factory() as db:
            project = Project(id=project_id, name="Tx Test Project")
            run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.RUNNING)
            query = Query(
                id=q_id,
                project_id=project_id,
                normalized_pattern="UPDATE items SET count = ? WHERE id = ?",
                raw_example="UPDATE items SET count = 5 WHERE id = 10",
            )
            db.add_all([project, run, query])
            await db.flush()

            t0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
            # Create a 2.5s transaction with 3 executions
            for i in range(3):
                db.add(
                    QueryExecution(
                        query_id=q_id,
                        analysis_run_id=run_id,
                        execution_time_ms=50.0,
                        timestamp=t0 + timedelta(seconds=i * 1.2),
                        transaction_id="tx-persist-long",
                        call_location_file="app/services/item.py",
                        call_location_line=45,
                    )
                )
            await db.commit()

            # Detect and persist
            findings = await analyze_and_persist_transactions(
                db=db,
                analysis_run_id=run_id,
                duration_threshold=1.0,
                auto_commit=True,
            )
            assert len(findings) == 1
            f = findings[0]
            assert f.type == FindingType.LONG_TRANSACTION
            assert f.severity == FindingSeverity.MEDIUM
            assert f.file_path == "app/services/item.py"
            assert f.line_number == 45

            # Verify in DB
            stmt = select(Finding).where(Finding.analysis_run_id == run_id)
            db_findings = (await db.execute(stmt)).scalars().all()
            assert len(db_findings) == 1

            stmt_rec = select(Recommendation).where(Recommendation.finding_id == f.id)
            rec = (await db.execute(stmt_rec)).scalar_one()
            assert "Shorten transaction 'tx-persist-long'" in rec.recommendation_text

    @pytest.mark.asyncio
    async def test_persist_deadlock_risk(self):
        """Verify DEADLOCK_RISK finding and recommendation are saved."""
        run_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())
        q1_id = str(uuid.uuid4())
        q2_id = str(uuid.uuid4())

        async with session_factory() as db:
            project = Project(id=project_id, name="Deadlock Test Project")
            run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.RUNNING)
            q_users = Query(
                id=q1_id,
                project_id=project_id,
                normalized_pattern="UPDATE users SET credit = ? WHERE id = ?",
                raw_example="UPDATE users SET credit = 100 WHERE id = 1",
            )
            q_orders = Query(
                id=q2_id,
                project_id=project_id,
                normalized_pattern="UPDATE orders SET amount = ? WHERE id = ?",
                raw_example="UPDATE orders SET amount = 50 WHERE id = 1",
            )
            db.add_all([project, run, q_users, q_orders])
            await db.flush()

            t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
            # Tx 1: users -> orders
            db.add(
                QueryExecution(
                    query_id=q1_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0,
                    transaction_id="tx-order-1",
                    call_location_file="app/checkout.py",
                    call_location_line=100,
                )
            )
            db.add(
                QueryExecution(
                    query_id=q2_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(milliseconds=10),
                    transaction_id="tx-order-1",
                    call_location_file="app/checkout.py",
                    call_location_line=105,
                )
            )

            # Tx 2: orders -> users
            db.add(
                QueryExecution(
                    query_id=q2_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(milliseconds=20),
                    transaction_id="tx-order-2",
                    call_location_file="app/refund.py",
                    call_location_line=50,
                )
            )
            db.add(
                QueryExecution(
                    query_id=q1_id,
                    analysis_run_id=run_id,
                    execution_time_ms=10.0,
                    timestamp=t0 + timedelta(milliseconds=30),
                    transaction_id="tx-order-2",
                    call_location_file="app/refund.py",
                    call_location_line=55,
                )
            )
            await db.commit()

            # Detect and persist
            findings = await detect_and_persist_deadlock_risks(
                db=db,
                analysis_run_id=run_id,
                auto_commit=True,
            )
            assert len(findings) == 1
            f = findings[0]
            assert f.type == FindingType.DEADLOCK_RISK
            assert f.severity == FindingSeverity.HIGH

            # Verify in DB
            stmt = select(Finding).where(Finding.analysis_run_id == run_id)
            db_findings = (await db.execute(stmt)).scalars().all()
            assert len(db_findings) == 1

            stmt_rec = select(Recommendation).where(Recommendation.finding_id == f.id)
            rec = (await db.execute(stmt_rec)).scalar_one()
            assert "Standardize table access and lock acquisition order" in rec.recommendation_text
