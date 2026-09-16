"""Lock Risk & Inconsistent Lock Order Detector (Deadlock Risk Analysis).

1. Queries `pg_locks` and `pg_stat_activity` from the TARGET database (read-only)
   to observe active lock-wait relationships and blocking chains.
2. Analyzes historical transaction sequences to detect inconsistent lock acquisition orders
   where two transactions acquire locks on resources in reverse/opposite order
   (e.g., Transaction A: users -> orders, Transaction B: orders -> users).
3. If an inconsistent lock-order pattern is found, creates a DEADLOCK_RISK finding.

CRITICAL REQUIREMENT (Section 30 Language Guarantee):
Always uses language like "potential risk" / "pattern detected".
NEVER claims "deadlock will occur" or "deadlock detected" (unless an actual deadlock
was logged by the database engine).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Sequence

import asyncpg
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import sqlglot
from sqlglot import exp

from app.analyzer.query_analyzer import to_utc_datetime
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Query,
    QueryExecution,
    Recommendation,
)

logger = logging.getLogger("app.detectors.lock_risk")


# ==============================================================================
# 1. Evidence Data Models
# ==============================================================================
@dataclass
class LockWaitInfo:
    """Telemetry describing an active lock wait in the target database."""

    blocked_pid: int
    blocked_user: str | None
    blocked_statement: str | None
    blocking_pid: int
    blocking_user: str | None
    blocking_statement: str | None
    locktype: str
    waiting_lock_mode: str
    held_lock_mode: str
    blocked_query_start: datetime | None = None
    blocking_query_start: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocked_pid": self.blocked_pid,
            "blocked_user": self.blocked_user,
            "blocked_statement": self.blocked_statement,
            "blocking_pid": self.blocking_pid,
            "blocking_user": self.blocking_user,
            "blocking_statement": self.blocking_statement,
            "locktype": self.locktype,
            "waiting_lock_mode": self.waiting_lock_mode,
            "held_lock_mode": self.held_lock_mode,
            "blocked_query_start": self.blocked_query_start.isoformat() if self.blocked_query_start else None,
            "blocking_query_start": self.blocking_query_start.isoformat() if self.blocking_query_start else None,
        }


@dataclass
class DeadlockRiskEvidence:
    """Structured evidence for an inconsistent lock order pattern between transactions."""

    transaction_a_id: str
    transaction_b_id: str
    resource_x: str
    resource_y: str
    tx_a_table_order: list[str]
    tx_b_table_order: list[str]
    tx_a_queries: list[str] = field(default_factory=list)
    tx_b_queries: list[str] = field(default_factory=list)
    tx_a_call_locations: list[dict[str, Any]] = field(default_factory=list)
    tx_b_call_locations: list[dict[str, Any]] = field(default_factory=list)
    has_mutations: bool = False
    severity: FindingSeverity = FindingSeverity.MEDIUM
    risk_assessment: str = ""

    def to_details_dict(self) -> dict[str, Any]:
        """Convert deadlock risk evidence into a dictionary for findings.details_json."""
        return {
            "detector": "DEADLOCK_RISK",
            "transaction_a_id": self.transaction_a_id,
            "transaction_b_id": self.transaction_b_id,
            "resource_x": self.resource_x,
            "resource_y": self.resource_y,
            "tx_a_table_order": self.tx_a_table_order,
            "tx_b_table_order": self.tx_b_table_order,
            "tx_a_queries": self.tx_a_queries,
            "tx_b_queries": self.tx_b_queries,
            "tx_a_call_locations": self.tx_a_call_locations,
            "tx_b_call_locations": self.tx_b_call_locations,
            "has_mutations": self.has_mutations,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "confidence_note": (
                "Potential risk: Pattern detected where multiple transactions access and lock "
                "tables in conflicting order. Under concurrent execution, opposite lock acquisition "
                "creates a potential risk of deadlock. Standardizing the order of table modifications "
                "eliminates this hazard."
            ),
        }


# ==============================================================================
# 2. SQL AST Table & Mutation Extraction
# ==============================================================================
def extract_tables_from_sql(sql: str) -> list[str]:
    """Extract accessed table names from a SQL statement in order of appearance."""
    if not sql or not sql.strip():
        return []

    try:
        parsed = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        return []

    if not parsed:
        return []

    tables: list[str] = []
    seen: set[str] = set()

    for table in parsed.find_all(exp.Table):
        t_name = table.name.lower()
        # Filter out obvious system catalogs or temp tables if empty
        if t_name and t_name not in seen:
            seen.add(t_name)
            tables.append(t_name)

    return tables


def is_mutation_query(sql: str) -> bool:
    """Check whether a SQL query performs or requests exclusive row/table locks."""
    if not sql or not sql.strip():
        return False

    try:
        parsed = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        # Fallback to string search for mutation keywords
        upper = sql.upper()
        return any(k in upper for k in ("UPDATE", "INSERT", "DELETE", "FOR UPDATE", "FOR SHARE"))

    if not parsed:
        return False

    # Check for direct mutation root expressions
    if isinstance(parsed, (exp.Insert, exp.Update, exp.Delete)):
        return True

    # Check for SELECT ... FOR UPDATE / FOR SHARE
    if isinstance(parsed, exp.Select):
        if parsed.args.get("locks") or "FOR UPDATE" in sql.upper() or "FOR SHARE" in sql.upper():
            return True

    return False


# ==============================================================================
# 3. Live Lock-Wait Inspection (Target Database Read-Only Query)
# ==============================================================================
LIVE_LOCK_WAIT_QUERY = """
SELECT
    blocked_locks.pid AS blocked_pid,
    blocked_activity.usename AS blocked_user,
    blocked_activity.query AS blocked_statement,
    blocking_locks.pid AS blocking_pid,
    blocking_activity.usename AS blocking_user,
    blocking_activity.query AS blocking_statement,
    blocked_locks.locktype,
    blocked_locks.mode AS waiting_lock_mode,
    blocking_locks.mode AS held_lock_mode,
    blocked_activity.query_start AS blocked_query_start,
    blocking_activity.query_start AS blocking_query_start
FROM pg_catalog.pg_locks blocked_locks
JOIN pg_catalog.pg_stat_activity blocked_activity ON blocked_activity.pid = blocked_locks.pid
JOIN pg_catalog.pg_locks blocking_locks 
    ON blocking_locks.locktype = blocked_locks.locktype
    AND blocking_locks.database IS NOT DISTINCT FROM blocked_locks.database
    AND blocking_locks.relation IS NOT DISTINCT FROM blocked_locks.relation
    AND blocking_locks.page IS NOT DISTINCT FROM blocked_locks.page
    AND blocking_locks.tuple IS NOT DISTINCT FROM blocked_locks.tuple
    AND blocking_locks.virtualxid IS NOT DISTINCT FROM blocked_locks.virtualxid
    AND blocking_locks.transactionid IS NOT DISTINCT FROM blocked_locks.transactionid
    AND blocking_locks.classid IS NOT DISTINCT FROM blocked_locks.classid
    AND blocking_locks.objid IS NOT DISTINCT FROM blocked_locks.objid
    AND blocking_locks.objsubid IS NOT DISTINCT FROM blocked_locks.objsubid
    AND blocking_locks.pid != blocked_locks.pid
JOIN pg_catalog.pg_stat_activity blocking_activity ON blocking_activity.pid = blocking_locks.pid
WHERE NOT blocked_locks.granted
  AND blocking_locks.granted;
"""


async def query_live_lock_waits(conn: asyncpg.Connection) -> list[LockWaitInfo]:
    """Query pg_locks and pg_stat_activity to inspect live blocking chains (strictly read-only)."""
    try:
        records = await conn.fetch(LIVE_LOCK_WAIT_QUERY)
    except Exception as e:
        logger.warning("Failed to query live pg_locks from target database: %s", e)
        return []

    waits: list[LockWaitInfo] = []
    for r in records:
        waits.append(
            LockWaitInfo(
                blocked_pid=r["blocked_pid"],
                blocked_user=r.get("blocked_user"),
                blocked_statement=r.get("blocked_statement"),
                blocking_pid=r["blocking_pid"],
                blocking_user=r.get("blocking_user"),
                blocking_statement=r.get("blocking_statement"),
                locktype=r.get("locktype", "relation"),
                waiting_lock_mode=r.get("waiting_lock_mode", "exclusive"),
                held_lock_mode=r.get("held_lock_mode", "exclusive"),
                blocked_query_start=r.get("blocked_query_start"),
                blocking_query_start=r.get("blocking_query_start"),
            )
        )
    return waits


# ==============================================================================
# 4. Historical Inconsistent Lock-Order Detection
# ==============================================================================
def detect_deadlock_risk_from_history(
    executions: Sequence[dict[str, Any] | Any],
) -> list[DeadlockRiskEvidence]:
    """Analyze transaction query sequences to detect conflicting lock acquisition orders.

    Identifies scenarios where:
      Transaction A accesses Table X then Table Y
      Transaction B accesses Table Y then Table X
    which represents a cyclic lock wait risk if executed concurrently.

    Language guarantee: Always uses "potential risk" / "pattern detected".
    """
    if not executions:
        return []

    # 1. Group executions by non-empty transaction_id
    tx_map: dict[str, list[dict[str, Any]]] = {}
    for item in executions:
        if isinstance(item, dict):
            tx_id = item.get("transaction_id")
            raw_sql = str(item.get("raw_sql") or item.get("query") or "")
            ts = to_utc_datetime(item.get("timestamp"))
            exec_time = float(item.get("execution_time_ms") or item.get("duration_ms") or 0.0)
            c_file = item.get("call_location_file")
            c_line = item.get("call_location_line")
        else:
            tx_id = getattr(item, "transaction_id", None)
            raw_sql = getattr(item, "raw_sql", "")
            ts = to_utc_datetime(getattr(item, "timestamp", None))
            exec_time = float(getattr(item, "execution_time_ms", 0.0))
            c_file = getattr(item, "call_location_file", None)
            c_line = getattr(item, "call_location_line", None)

        if not tx_id:
            continue

        tx_map.setdefault(str(tx_id), []).append(
            {
                "raw_sql": raw_sql,
                "timestamp": ts,
                "execution_time_ms": exec_time,
                "call_location_file": c_file,
                "call_location_line": c_line,
            }
        )

    # Need at least 2 distinct transactions to compare
    if len(tx_map) < 2:
        return []

    # 2. Extract ordered unique table sequences per transaction
    tx_table_orders: dict[str, list[str]] = {}
    tx_mutations: dict[str, set[str]] = {}
    tx_queries_list: dict[str, list[str]] = {}
    tx_call_locations: dict[str, list[dict[str, Any]]] = {}

    for tx_id, items in tx_map.items():
        items.sort(key=lambda x: x["timestamp"])

        ordered_tables: list[str] = []
        mutated: set[str] = set()
        queries: list[str] = []
        locs: list[dict[str, Any]] = []

        for it in items:
            sql = it["raw_sql"]
            if not sql:
                continue
            queries.append(sql)

            tables = extract_tables_from_sql(sql)
            is_mut = is_mutation_query(sql)

            for t in tables:
                if t not in ordered_tables:
                    ordered_tables.append(t)
                if is_mut:
                    mutated.add(t)

            if it.get("call_location_file"):
                loc_dict = {"file": it["call_location_file"], "line": it["call_location_line"]}
                if loc_dict not in locs:
                    locs.append(loc_dict)

        tx_table_orders[tx_id] = ordered_tables
        tx_mutations[tx_id] = mutated
        tx_queries_list[tx_id] = queries
        tx_call_locations[tx_id] = locs

    findings: list[DeadlockRiskEvidence] = []
    seen_pairs: set[tuple[str, str, str, str]] = set()

    # 3. Compare all pairs of transactions (Tx A, Tx B)
    tx_ids = sorted(tx_table_orders.keys())
    for i in range(len(tx_ids)):
        tx_a = tx_ids[i]
        order_a = tx_table_orders[tx_a]
        if len(order_a) < 2:
            continue

        for j in range(i + 1, len(tx_ids)):
            tx_b = tx_ids[j]
            order_b = tx_table_orders[tx_b]
            if len(order_b) < 2:
                continue

            # Compare pairs of tables in Tx A
            for idx_ax in range(len(order_a)):
                table_x = order_a[idx_ax]
                for idx_ay in range(idx_ax + 1, len(order_a)):
                    table_y = order_a[idx_ay]

                    # In Tx A: table_x appears before table_y (idx_ax < idx_ay)
                    # Check if in Tx B: table_y appears before table_x
                    if table_x in order_b and table_y in order_b:
                        idx_bx = order_b.index(table_x)
                        idx_by = order_b.index(table_y)

                        if idx_by < idx_bx:
                            # Inconsistent lock order detected:
                            # Tx A locks table_x -> table_y
                            # Tx B locks table_y -> table_x
                            pair_key = (
                                min(tx_a, tx_b),
                                max(tx_a, tx_b),
                                min(table_x, table_y),
                                max(table_x, table_y),
                            )
                            if pair_key in seen_pairs:
                                continue
                            seen_pairs.add(pair_key)

                            # Determine whether mutations are involved
                            has_mut_a = bool({table_x, table_y} & tx_mutations[tx_a])
                            has_mut_b = bool({table_x, table_y} & tx_mutations[tx_b])
                            has_mutations = has_mut_a or has_mut_b

                            # Severity: mutations take exclusive locks -> HIGH, read-only -> MEDIUM
                            severity = FindingSeverity.HIGH if has_mutations else FindingSeverity.MEDIUM

                            risk_text = (
                                f"Potential risk: Inconsistent lock order pattern detected between "
                                f"transaction '{tx_a}' and transaction '{tx_b}'. "
                                f"Transaction '{tx_a}' accessed '{table_x}' before '{table_y}', "
                                f"whereas transaction '{tx_b}' accessed '{table_y}' before '{table_x}'. "
                                f"Under concurrent execution, inverted lock acquisition order creates a "
                                f"potential risk of deadlock."
                            )

                            findings.append(
                                DeadlockRiskEvidence(
                                    transaction_a_id=tx_a,
                                    transaction_b_id=tx_b,
                                    resource_x=table_x,
                                    resource_y=table_y,
                                    tx_a_table_order=order_a,
                                    tx_b_table_order=order_b,
                                    tx_a_queries=tx_queries_list[tx_a],
                                    tx_b_queries=tx_queries_list[tx_b],
                                    tx_a_call_locations=tx_call_locations[tx_a],
                                    tx_b_call_locations=tx_call_locations[tx_b],
                                    has_mutations=has_mutations,
                                    severity=severity,
                                    risk_assessment=risk_text,
                                )
                            )

    return findings


# ==============================================================================
# 5. Database Persistence Service
# ==============================================================================
async def detect_and_persist_deadlock_risks(
    db: AsyncSession,
    analysis_run_id: str,
    auto_commit: bool = True,
) -> list[Finding]:
    """Fetch executions for analysis_run_id, analyze lock orders, and persist DEADLOCK_RISK findings."""
    stmt = (
        select(QueryExecution, Query.normalized_pattern, Query.raw_example)
        .join(Query, QueryExecution.query_id == Query.id)
        .where(
            QueryExecution.analysis_run_id == analysis_run_id,
            QueryExecution.transaction_id.isnot(None),
        )
        .order_by(QueryExecution.timestamp.asc(), QueryExecution.id.asc())
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    exec_items: list[dict[str, Any]] = []
    for exec_row, norm_pattern, raw_ex in rows:
        exec_items.append(
            {
                "raw_sql": raw_ex or norm_pattern,
                "normalized_pattern": norm_pattern,
                "timestamp": exec_row.timestamp,
                "execution_time_ms": exec_row.execution_time_ms,
                "transaction_id": exec_row.transaction_id,
                "call_location_file": exec_row.call_location_file,
                "call_location_line": exec_row.call_location_line,
            }
        )

    evidence_list = detect_deadlock_risk_from_history(exec_items)

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        # Determine primary file and line from Tx A or Tx B call locations
        loc = (
            evidence.tx_a_call_locations[0]
            if evidence.tx_a_call_locations
            else (evidence.tx_b_call_locations[0] if evidence.tx_b_call_locations else None)
        )
        file_path = loc["file"] if loc else None
        line_num = loc["line"] if loc else None

        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.DEADLOCK_RISK,
            severity=evidence.severity,
            file_path=file_path,
            line_number=line_num,
            details_json=evidence.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        # Recommendation: standardize resource acquisition order
        std_order = sorted([evidence.resource_x, evidence.resource_y])
        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Standardize table access and lock acquisition order across transactions '{evidence.transaction_a_id}' "
                f"and '{evidence.transaction_b_id}'. Always acquire locks in a globally consistent order "
                f"(e.g., '{std_order[0]}' before '{std_order[1]}') to eliminate cyclic lock wait hazards."
            ),
            suggested_code=(
                f"# Ensure consistent lock acquisition order across services:\n"
                f"# Both transactions should access '{std_order[0]}' before '{std_order[1]}':\n"
                f"async with session.begin():\n"
                f"    await session.execute(update({std_order[0]})...)\n"
                f"    await session.execute(update({std_order[1]})...)"
            ),
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
