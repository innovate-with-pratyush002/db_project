"""Repeated Query Detector (Redundant Execution within Request/Transaction Context).

Identifies queries where the exact same normalized query pattern is executed
redundantly multiple times within a single transaction or request time window.
Distinct from N+1: N+1 involves different child queries (e.g. id=1, id=2), whereas
REPEATED_QUERY involves the identical query pattern repeating (e.g. loading current
user or global settings 5+ times within one HTTP request).

Adheres strictly to Section 30 design principles: reports 'possible risk',
never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.query_analyzer import normalize_query, to_utc_datetime
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Query,
    QueryExecution,
    Recommendation,
)

logger = logging.getLogger("app.detectors.repeated_query")

DEFAULT_REPEAT_THRESHOLD = 5
DEFAULT_WINDOW_SECONDS = 2.0


# ==============================================================================
# 1. Evidence Data Model
# ==============================================================================
@dataclass
class RepeatedQueryEvidence:
    """Structured evidence for a repeated query pattern evaluation."""

    normalized_pattern: str
    raw_example: str
    repeat_count: int
    context_identifier: str | None
    total_execution_time_ms: float
    avg_execution_time_ms: float
    call_locations: list[dict[str, Any]] = field(default_factory=list)
    severity: FindingSeverity = FindingSeverity.LOW
    risk_assessment: str = ""

    def to_details_dict(self) -> dict[str, Any]:
        """Convert evidence into a dictionary for findings.details_json."""
        return {
            "detector": "REPEATED_QUERY",
            "normalized_pattern": self.normalized_pattern,
            "raw_example": self.raw_example,
            "repeat_count": self.repeat_count,
            "context_identifier": self.context_identifier,
            "total_execution_time_ms": round(self.total_execution_time_ms, 3),
            "avg_execution_time_ms": round(self.avg_execution_time_ms, 3),
            "call_locations": self.call_locations,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "context_note": (
                "Possible risk: The exact same query pattern was executed redundantly within "
                "a single request/transaction context. This typically indicates missing request-scoped "
                "caching, lack of an identity map, or redundant middleware checks."
            ),
        }


# ==============================================================================
# 2. Severity Calculation
# ==============================================================================
def calculate_repeated_query_severity(repeat_count: int) -> FindingSeverity:
    """Calculate severity based on repetition count: >=20 HIGH, 10-19 MEDIUM, 5-9 LOW."""
    if repeat_count >= 20:
        return FindingSeverity.HIGH
    elif repeat_count >= 10:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 3. Detector Core Logic
# ==============================================================================
def detect_repeated_queries(
    executions: Sequence[dict[str, Any] | Any],
    repeat_threshold: int = DEFAULT_REPEAT_THRESHOLD,
    time_window_seconds: float = DEFAULT_WINDOW_SECONDS,
) -> list[RepeatedQueryEvidence]:
    """Scan query executions and detect identical query patterns repeating within a context.

    Groups executions by transaction_id if present, or by a sliding time window.
    If the same normalized pattern executes >= repeat_threshold times, a finding is created.
    """
    if len(executions) < repeat_threshold:
        return []

    # Parse and normalize executions
    normalized_items: list[dict[str, Any]] = []
    for item in executions:
        if isinstance(item, dict):
            raw_sql = str(item.get("raw_sql") or item.get("query") or "")
            pattern = item.get("normalized_pattern") or normalize_query(raw_sql)
            ts = to_utc_datetime(item.get("timestamp"))
            dur = float(item.get("execution_time_ms") or item.get("duration_ms") or 0.0)
            tx_id = item.get("transaction_id")
            c_file = item.get("call_location_file")
            c_line = item.get("call_location_line")
        else:
            raw_sql = getattr(item, "raw_sql", "")
            pattern = getattr(item, "normalized_pattern", None) or normalize_query(raw_sql)
            ts = to_utc_datetime(getattr(item, "timestamp", None))
            dur = float(getattr(item, "execution_time_ms", 0.0))
            tx_id = getattr(item, "transaction_id", None)
            c_file = getattr(item, "call_location_file", None)
            c_line = getattr(item, "call_location_line", None)

        if not pattern:
            continue

        normalized_items.append(
            {
                "raw_sql": raw_sql,
                "normalized_pattern": pattern,
                "timestamp": ts,
                "execution_time_ms": dur,
                "transaction_id": tx_id,
                "call_location_file": c_file,
                "call_location_line": c_line,
            }
        )

    # Group by context: transaction_id if available, otherwise by time window clusters
    context_buckets: dict[str, list[dict[str, Any]]] = {}

    # Separate items with explicit transaction_id vs timestamp clustering
    tx_items: dict[str, list[dict[str, Any]]] = {}
    time_items: list[dict[str, Any]] = []

    for item in normalized_items:
        if item["transaction_id"]:
            tx_items.setdefault(item["transaction_id"], []).append(item)
        else:
            time_items.append(item)

    # 1. Evaluate transaction buckets
    for tx_id, items_in_tx in tx_items.items():
        pattern_counts: dict[str, list[dict[str, Any]]] = {}
        for it in items_in_tx:
            pattern_counts.setdefault(it["normalized_pattern"], []).append(it)
        for pat, group in pattern_counts.items():
            if len(group) >= repeat_threshold:
                context_buckets[f"tx:{tx_id}:{pat}"] = group

    # 2. Evaluate time-window clusters for executions without an explicit transaction_id
    if time_items:
        time_items.sort(key=lambda x: x["timestamp"])
        i = 0
        while i < len(time_items):
            base_item = time_items[i]
            target_pattern = base_item["normalized_pattern"]
            matching_in_window: list[dict[str, Any]] = [base_item]

            j = i + 1
            while j < len(time_items):
                curr = time_items[j]
                elapsed = (curr["timestamp"] - base_item["timestamp"]).total_seconds()
                if elapsed > time_window_seconds:
                    break
                if curr["normalized_pattern"] == target_pattern:
                    matching_in_window.append(curr)
                j += 1

            if len(matching_in_window) >= repeat_threshold:
                bucket_key = f"window:{base_item['timestamp'].isoformat()}:{target_pattern}"
                context_buckets[bucket_key] = matching_in_window
                i = j  # advance past this window
            else:
                i += 1

    findings: list[RepeatedQueryEvidence] = []
    for ctx_key, group in context_buckets.items():
        count = len(group)
        durations = [g["execution_time_ms"] for g in group]
        total_time = sum(durations)
        avg_time = total_time / count if count > 0 else 0.0
        sample = group[0]
        pattern = sample["normalized_pattern"]
        example = sample["raw_sql"]
        tx_id = sample.get("transaction_id")

        locs: list[dict[str, Any]] = []
        for g in group:
            if g.get("call_location_file"):
                loc_dict = {"file": g["call_location_file"], "line": g["call_location_line"]}
                if loc_dict not in locs:
                    locs.append(loc_dict)

        severity = calculate_repeated_query_severity(count)
        risk = (
            f"Possible performance risk: Query pattern '{pattern}' was executed {count} times "
            f"within a single context ({round(total_time, 2)}ms cumulative latency). "
            "Consider caching query results in memory to avoid duplicate database queries."
        )

        findings.append(
            RepeatedQueryEvidence(
                normalized_pattern=pattern,
                raw_example=example,
                repeat_count=count,
                context_identifier=tx_id or ctx_key.split(":")[1],
                total_execution_time_ms=total_time,
                avg_execution_time_ms=avg_time,
                call_locations=locs,
                severity=severity,
                risk_assessment=risk,
            )
        )

    return findings


# ==============================================================================
# 4. Database Persistence Service
# ==============================================================================
async def detect_and_persist_repeated_queries(
    db: AsyncSession,
    analysis_run_id: str,
    repeat_threshold: int = DEFAULT_REPEAT_THRESHOLD,
    time_window_seconds: float = DEFAULT_WINDOW_SECONDS,
    auto_commit: bool = True,
) -> list[Finding]:
    """Fetch executions for analysis_run_id, detect repeated queries, and persist Finding records."""
    stmt = (
        select(QueryExecution, Query.normalized_pattern, Query.raw_example)
        .join(Query, QueryExecution.query_id == Query.id)
        .where(QueryExecution.analysis_run_id == analysis_run_id)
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

    evidence_list = detect_repeated_queries(
        executions=exec_items,
        repeat_threshold=repeat_threshold,
        time_window_seconds=time_window_seconds,
    )

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        file_path = evidence.call_locations[0]["file"] if evidence.call_locations else None
        line_num = evidence.call_locations[0]["line"] if evidence.call_locations else None

        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.REPEATED_QUERY,
            severity=evidence.severity,
            file_path=file_path,
            line_number=line_num,
            details_json=evidence.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Cache the result of '{evidence.normalized_pattern}' within the request/transaction lifecycle "
                f"to eliminate {evidence.repeat_count} redundant database round-trips."
            ),
            suggested_code=(
                "# Example request-scoped caching (memoization):\n"
                "# @cache_for_request\n"
                "# async def get_resource(...): ..."
            ),
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
