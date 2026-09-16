"""Transaction Analyzer (Duration, Query Volume, and Long Transaction Detector).

Analyzes database transaction telemetry by grouping query executions by transaction_id.
Calculates total wall-clock duration, query count, cumulative query time, and application
latency (idle time while holding open locks). Detects LONG_TRANSACTION findings when
duration exceeds a configurable threshold (default: 1.0s) or query count exceeds a
configurable threshold (default: 10 queries).

Adheres strictly to Section 30 design principles: reports 'possible risk',
never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.query_analyzer import to_utc_datetime
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Query,
    QueryExecution,
    Recommendation,
)

logger = logging.getLogger("app.analyzer.transaction_analyzer")

DEFAULT_DURATION_THRESHOLD_SECONDS = 1.0
DEFAULT_QUERY_COUNT_THRESHOLD = 10


# ==============================================================================
# 1. Transaction Summary & Evidence Data Model
# ==============================================================================
@dataclass
class TransactionSummary:
    """Aggregated telemetry and metrics for a single database transaction."""

    transaction_id: str
    query_count: int
    duration_seconds: float
    total_query_time_ms: float
    app_latency_ms: float
    start_time: datetime
    end_time: datetime
    queries: list[dict[str, Any]] = field(default_factory=list)
    call_locations: list[dict[str, Any]] = field(default_factory=list)
    is_long_transaction: bool = False
    severity: FindingSeverity = FindingSeverity.LOW
    risk_assessment: str = ""

    def to_details_dict(self) -> dict[str, Any]:
        """Convert transaction summary into details dictionary for findings.details_json."""
        return {
            "detector": "LONG_TRANSACTION",
            "transaction_id": self.transaction_id,
            "query_count": self.query_count,
            "duration_seconds": round(self.duration_seconds, 3),
            "total_query_time_ms": round(self.total_query_time_ms, 3),
            "app_latency_ms": round(self.app_latency_ms, 3),
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat(),
            "queries": self.queries[:20],  # Include up to 20 representative queries
            "call_locations": self.call_locations,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "context_note": (
                "Possible risk: Long-running transactions hold database row/table locks, "
                "inhibit table VACUUM cleanup (table bloat), and exhaust database connection pools. "
                "Application processing time within the transaction boundary should be minimized."
            ),
        }


# ==============================================================================
# 2. Severity Calculation
# ==============================================================================
def calculate_long_transaction_severity(duration_seconds: float, query_count: int) -> FindingSeverity:
    """Calculate finding severity based on transaction duration and query count.

    - HIGH: duration >= 5.0s or query_count >= 50
    - MEDIUM: duration >= 2.0s or query_count >= 20
    - LOW: duration > threshold or query_count > threshold
    """
    if duration_seconds >= 5.0 or query_count >= 50:
        return FindingSeverity.HIGH
    if duration_seconds >= 2.0 or query_count >= 20:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 3. Core Transaction Analyzer Logic
# ==============================================================================
def analyze_transactions(
    executions: Sequence[dict[str, Any] | Any],
    duration_threshold: float = DEFAULT_DURATION_THRESHOLD_SECONDS,
    query_count_threshold: int = DEFAULT_QUERY_COUNT_THRESHOLD,
    only_long_transactions: bool = False,
) -> list[TransactionSummary]:
    """Group query executions by transaction_id and calculate metrics.

    Args:
        executions: Sequence of QueryExecution objects or dictionaries.
        duration_threshold: Seconds threshold to flag a long transaction (default 1.0s).
        query_count_threshold: Query count threshold to flag a transaction (default 10).
        only_long_transactions: If True, only returns summaries for transactions exceeding thresholds.

    Returns:
        List of TransactionSummary instances.
    """
    if not executions:
        return []

    # Group items by non-empty transaction_id
    tx_groups: dict[str, list[dict[str, Any]]] = {}

    for item in executions:
        if isinstance(item, dict):
            tx_id = item.get("transaction_id")
            raw_sql = str(item.get("raw_sql") or item.get("query") or "")
            pattern = item.get("normalized_pattern") or raw_sql
            ts = to_utc_datetime(item.get("timestamp"))
            exec_time_ms = float(item.get("execution_time_ms") or item.get("duration_ms") or 0.0)
            c_file = item.get("call_location_file")
            c_line = item.get("call_location_line")
        else:
            tx_id = getattr(item, "transaction_id", None)
            raw_sql = getattr(item, "raw_sql", "")
            pattern = getattr(item, "normalized_pattern", None) or raw_sql
            ts = to_utc_datetime(getattr(item, "timestamp", None))
            exec_time_ms = float(getattr(item, "execution_time_ms", 0.0))
            c_file = getattr(item, "call_location_file", None)
            c_line = getattr(item, "call_location_line", None)

        if not tx_id:
            continue

        tx_groups.setdefault(str(tx_id), []).append(
            {
                "raw_sql": raw_sql,
                "normalized_pattern": pattern,
                "timestamp": ts,
                "execution_time_ms": exec_time_ms,
                "call_location_file": c_file,
                "call_location_line": c_line,
            }
        )

    results: list[TransactionSummary] = []

    for tx_id, items in tx_groups.items():
        if not items:
            continue

        # Sort chronologically by start timestamp
        items.sort(key=lambda x: x["timestamp"])

        query_count = len(items)
        first_item = items[0]
        last_item = items[-1]

        start_time = first_item["timestamp"]
        end_time = last_item["timestamp"] + timedelta(milliseconds=last_item["execution_time_ms"])

        wall_clock_seconds = (end_time - start_time).total_seconds()
        total_query_time_ms = sum(x["execution_time_ms"] for x in items)
        query_time_seconds = total_query_time_ms / 1000.0

        # Duration is the maximum of wall-clock time and sum of query execution times
        duration_seconds = max(wall_clock_seconds, query_time_seconds, 0.0)
        app_latency_ms = max(0.0, (duration_seconds * 1000.0) - total_query_time_ms)

        is_long = (duration_seconds > duration_threshold) or (query_count > query_count_threshold)

        if only_long_transactions and not is_long:
            continue

        severity = (
            calculate_long_transaction_severity(duration_seconds, query_count)
            if is_long
            else FindingSeverity.LOW
        )

        reasons = []
        if duration_seconds > duration_threshold:
            reasons.append(
                f"duration ({duration_seconds:.2f}s) exceeded threshold of {duration_threshold:.2f}s"
            )
        if query_count > query_count_threshold:
            reasons.append(
                f"query count ({query_count}) exceeded threshold of {query_count_threshold}"
            )

        risk_assessment = (
            f"Possible risk: Transaction '{tx_id}' flagged as LONG_TRANSACTION because "
            + " and ".join(reasons)
            + f". Total query time: {total_query_time_ms:.1f}ms; Application latency in tx: {app_latency_ms:.1f}ms."
            if is_long
            else f"Transaction '{tx_id}' completed normally within thresholds."
        )

        # Collect distinct call locations
        locs: list[dict[str, Any]] = []
        for it in items:
            if it.get("call_location_file"):
                loc_dict = {"file": it["call_location_file"], "line": it["call_location_line"]}
                if loc_dict not in locs:
                    locs.append(loc_dict)

        queries_summary = [
            {
                "query": it["raw_sql"] or it["normalized_pattern"],
                "execution_time_ms": round(it["execution_time_ms"], 2),
            }
            for it in items
        ]

        summary = TransactionSummary(
            transaction_id=tx_id,
            query_count=query_count,
            duration_seconds=duration_seconds,
            total_query_time_ms=total_query_time_ms,
            app_latency_ms=app_latency_ms,
            start_time=start_time,
            end_time=end_time,
            queries=queries_summary,
            call_locations=locs,
            is_long_transaction=is_long,
            severity=severity,
            risk_assessment=risk_assessment,
        )
        results.append(summary)

    # Sort results by duration descending
    results.sort(key=lambda s: s.duration_seconds, reverse=True)
    return results


# ==============================================================================
# 4. Database Persistence Service
# ==============================================================================
async def analyze_and_persist_transactions(
    db: AsyncSession,
    analysis_run_id: str,
    duration_threshold: float = DEFAULT_DURATION_THRESHOLD_SECONDS,
    query_count_threshold: int = DEFAULT_QUERY_COUNT_THRESHOLD,
    auto_commit: bool = True,
) -> list[Finding]:
    """Fetch query executions for analysis_run_id, detect long transactions, and persist Finding records."""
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

    long_transactions = analyze_transactions(
        executions=exec_items,
        duration_threshold=duration_threshold,
        query_count_threshold=query_count_threshold,
        only_long_transactions=True,
    )

    created_findings: list[Finding] = []
    for tx in long_transactions:
        file_path = tx.call_locations[0]["file"] if tx.call_locations else None
        line_num = tx.call_locations[0]["line"] if tx.call_locations else None

        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.LONG_TRANSACTION,
            severity=tx.severity,
            file_path=file_path,
            line_number=line_num,
            details_json=tx.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Shorten transaction '{tx.transaction_id}' duration (currently {tx.duration_seconds:.2f}s "
                f"across {tx.query_count} queries, with {tx.app_latency_ms:.1f}ms in application processing). "
                "Execute non-database operations (such as external HTTP calls, file I/O, and CPU-intensive parsing) "
                "outside the transaction block to release row locks and reduce connection pool exhaustion."
            ),
            suggested_code=(
                "# Refactor to minimize transaction scope:\n"
                "# 1. Perform external calls and prep work outside the transaction:\n"
                "#    external_payload = await fetch_remote_service()\n"
                "# 2. Keep the transaction block atomic and concise:\n"
                "#    async with session.begin():\n"
                "#        await session.execute(...)"
            ),
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
