"""N+1 Query Pattern Detector and Scalability Projection Engine.

Identifies N+1 query patterns within an analysis run where a parent query is
immediately followed by multiple executions of the same child query pattern.
Computes mathematical scalability projections (10K, 100K, 1M record scale)
and assigns finding severity based on query count and projected impact.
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

logger = logging.getLogger("app.detectors.n_plus_one")

SCALABILITY_DISCLAIMER = (
    "Theoretical scalability projection assuming linear O(N) scaling with data volume. "
    "Actual runtime performance may vary depending on database caching, network latency, and index usage."
)


# ==============================================================================
# 1. Scalability Projections & Data Models
# ==============================================================================
def format_duration(ms: float) -> str:
    """Format milliseconds into human-readable duration (ms, s, m, h)."""
    if ms < 1000:
        return f"{round(ms, 1)}ms"
    seconds = ms / 1000.0
    if seconds < 60:
        return f"{round(seconds, 1)}s"
    minutes = seconds / 60.0
    if minutes < 60:
        return f"{round(minutes, 1)}m"
    hours = minutes / 60.0
    return f"{round(hours, 1)}h"


@dataclass
class ScalabilityProjection:
    """Estimated query volume and duration at future dataset scales."""

    volume: int
    projected_queries: int
    estimated_duration_ms: float | None
    formatted_duration: str | None


@dataclass
class ExecutionTraceItem:
    """Internal normalized representation of a single query execution."""

    raw_sql: str
    normalized_pattern: str
    timestamp: datetime
    execution_time_ms: float
    call_location_file: str | None = None
    call_location_line: int | None = None
    transaction_id: str | None = None

    def __post_init__(self) -> None:
        self.timestamp = to_utc_datetime(self.timestamp)


    @classmethod
    def from_item(cls, item: Any) -> ExecutionTraceItem:
        """Coerce dict, ORM model, or query telemetry item into ExecutionTraceItem."""
        if isinstance(item, dict):
            raw_sql = str(item.get("raw_sql") or item.get("query") or "")
            pattern = item.get("normalized_pattern") or normalize_query(raw_sql)
            return cls(
                raw_sql=raw_sql,
                normalized_pattern=pattern,
                timestamp=to_utc_datetime(item.get("timestamp")),
                execution_time_ms=float(item.get("execution_time_ms") or item.get("duration_ms") or 0.0),
                call_location_file=item.get("call_location_file"),
                call_location_line=item.get("call_location_line"),
                transaction_id=item.get("transaction_id"),
            )

        raw_sql = getattr(item, "raw_sql", "")
        pattern = getattr(item, "normalized_pattern", None)
        if not pattern and raw_sql:
            pattern = normalize_query(raw_sql)
        elif not pattern:
            pattern = ""

        return cls(
            raw_sql=raw_sql,
            normalized_pattern=pattern,
            timestamp=to_utc_datetime(getattr(item, "timestamp", None)),
            execution_time_ms=float(getattr(item, "execution_time_ms", 0.0)),
            call_location_file=getattr(item, "call_location_file", None),
            call_location_line=getattr(item, "call_location_line", None),
            transaction_id=getattr(item, "transaction_id", None),
        )


@dataclass
class NPlusOnePatternResult:
    """Result details for a single detected N+1 query pattern."""

    parent_query: str
    parent_pattern: str
    child_pattern: str
    child_example: str
    occurrence_count: int
    file_path: str | None
    line_number: int | None
    parent_file_path: str | None
    parent_line_number: int | None
    total_duration_ms: float
    avg_duration_ms: float
    first_child_timestamp: datetime
    last_child_timestamp: datetime
    severity: FindingSeverity
    projections: list[ScalabilityProjection] = field(default_factory=list)
    disclaimer: str = SCALABILITY_DISCLAIMER

    def to_details_dict(self) -> dict[str, Any]:
        """Serialize finding details into a JSON-compatible dictionary for findings.details_json."""
        return {
            "detector": "N_PLUS_ONE",
            "parent_query": self.parent_query,
            "parent_pattern": self.parent_pattern,
            "child_pattern": self.child_pattern,
            "child_example": self.child_example,
            "occurrence_count": self.occurrence_count,
            "call_location": {
                "file": self.file_path,
                "line": self.line_number,
            },
            "parent_call_location": {
                "file": self.parent_file_path,
                "line": self.parent_line_number,
            },
            "total_child_execution_time_ms": round(self.total_duration_ms, 3),
            "avg_child_execution_time_ms": round(self.avg_duration_ms, 3),
            "first_child_seen": self.first_child_timestamp.isoformat(),
            "last_child_seen": self.last_child_timestamp.isoformat(),
            "severity": self.severity.value,
            "scalability_projections": [
                {
                    "dataset_volume": p.volume,
                    "projected_queries": p.projected_queries,
                    "estimated_duration_ms": p.estimated_duration_ms,
                    "formatted_duration": p.formatted_duration,
                }
                for p in self.projections
            ],
            "disclaimer": self.disclaimer,
        }


# ==============================================================================
# 2. Calculation Helpers
# ==============================================================================
def calculate_n_plus_one_severity(
    occurrence_count: int,
    total_duration_ms: float = 0.0,
) -> FindingSeverity:
    """Calculate severity based on query count: >50 = HIGH, 10-50 = MEDIUM, <10 = LOW."""
    if occurrence_count > 50:
        return FindingSeverity.HIGH
    elif occurrence_count >= 10:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


def compute_scalability_projections(
    occurrence_count: int,
    avg_duration_ms: float,
    volumes: Sequence[int] | None = None,
) -> list[ScalabilityProjection]:
    """Estimate query count and total latency at future dataset volumes."""
    target_volumes = volumes if volumes is not None else [10_000, 100_000, 1_000_000]
    projections: list[ScalabilityProjection] = []

    for vol in target_volumes:
        est_ms = round(vol * avg_duration_ms, 2) if avg_duration_ms > 0 else None
        formatted = format_duration(est_ms) if est_ms is not None else None
        projections.append(
            ScalabilityProjection(
                volume=vol,
                projected_queries=vol,
                estimated_duration_ms=est_ms,
                formatted_duration=formatted,
            )
        )

    return projections


# ==============================================================================
# 3. Detection Engine (In-Memory Sequence Scanning)
# ==============================================================================
def detect_n_plus_one_patterns(
    executions: Sequence[ExecutionTraceItem | dict[str, Any] | Any],
    threshold: int = 3,
    time_window_seconds: float = 2.0,
    projection_volumes: Sequence[int] | None = None,
) -> list[NPlusOnePatternResult]:
    """Scan an ordered sequence of query executions and detect N+1 query loops.

    An N+1 pattern is detected when a parent query is immediately followed by
    the same child query pattern at least `threshold` times within `time_window_seconds`.
    """
    if len(executions) < (threshold + 1):
        return []

    # Coerce items to ExecutionTraceItem and sort by timestamp
    items = [
        item if isinstance(item, ExecutionTraceItem) else ExecutionTraceItem.from_item(item)
        for item in executions
    ]
    items.sort(key=lambda x: x.timestamp)

    detected: list[NPlusOnePatternResult] = []
    i = 0

    while i < len(items) - 1:
        parent = items[i]
        first_child = items[i + 1]
        child_pattern = first_child.normalized_pattern

        # Parent and child patterns must be distinct
        if not child_pattern or child_pattern == parent.normalized_pattern:
            i += 1
            continue

        # Look ahead for consecutive executions matching child_pattern
        j = i + 1
        while j < len(items):
            current = items[j]
            if current.normalized_pattern != child_pattern:
                break
            # Time window condition between consecutive executions
            elapsed = (current.timestamp - items[j - 1].timestamp).total_seconds()
            if elapsed > time_window_seconds:
                break
            j += 1

        child_count = j - (i + 1)
        if child_count >= threshold:
            child_slice = items[i + 1 : j]
            total_dur = sum(c.execution_time_ms for c in child_slice)
            avg_dur = total_dur / child_count if child_count > 0 else 0.0

            # Determine primary call location from child executions
            call_locations = [
                (c.call_location_file, c.call_location_line)
                for c in child_slice
                if c.call_location_file
            ]
            file_path, line_number = call_locations[0] if call_locations else (None, None)

            severity = calculate_n_plus_one_severity(child_count, total_dur)
            projections = compute_scalability_projections(child_count, avg_dur, projection_volumes)

            result = NPlusOnePatternResult(
                parent_query=parent.raw_sql,
                parent_pattern=parent.normalized_pattern,
                child_pattern=child_pattern,
                child_example=child_slice[0].raw_sql,
                occurrence_count=child_count,
                file_path=file_path,
                line_number=line_number,
                parent_file_path=parent.call_location_file,
                parent_line_number=parent.call_location_line,
                total_duration_ms=round(total_dur, 3),
                avg_duration_ms=round(avg_dur, 3),
                first_child_timestamp=child_slice[0].timestamp,
                last_child_timestamp=child_slice[-1].timestamp,
                severity=severity,
                projections=projections,
                disclaimer=SCALABILITY_DISCLAIMER,
            )
            detected.append(result)

            # Advance pointer past the detected child burst to prevent duplicate sub-windows
            i = j
        else:
            i += 1

    return detected


# ==============================================================================
# 4. Async Service: Detect & Persist to Database
# ==============================================================================
async def detect_and_persist_n_plus_one(
    db: AsyncSession,
    analysis_run_id: str,
    threshold: int = 3,
    time_window_seconds: float = 2.0,
    projection_volumes: Sequence[int] | None = None,
    auto_commit: bool = True,
) -> list[Finding]:
    """Scan query executions for an analysis_run_id, detect N+1 patterns, and persist findings.

    Creates Finding records with type=N_PLUS_ONE and remediation Recommendation records.
    """
    # Fetch all executions for this analysis run ordered chronologically
    stmt = (
        select(QueryExecution, Query.normalized_pattern, Query.raw_example)
        .join(Query, QueryExecution.query_id == Query.id)
        .where(QueryExecution.analysis_run_id == analysis_run_id)
        .order_by(QueryExecution.timestamp.asc(), QueryExecution.id.asc())
    )
    res = await db.execute(stmt)
    rows = res.all()

    if not rows:
        return []

    # Map rows to ExecutionTraceItem
    trace_items: list[ExecutionTraceItem] = []
    for exec_row, normalized_pattern, raw_example in rows:
        trace_items.append(
            ExecutionTraceItem(
                raw_sql=raw_example or normalized_pattern,
                normalized_pattern=normalized_pattern,
                timestamp=exec_row.timestamp,
                execution_time_ms=exec_row.execution_time_ms,
                call_location_file=exec_row.call_location_file,
                call_location_line=exec_row.call_location_line,
                transaction_id=exec_row.transaction_id,
            )
        )

    # Detect patterns
    patterns = detect_n_plus_one_patterns(
        executions=trace_items,
        threshold=threshold,
        time_window_seconds=time_window_seconds,
        projection_volumes=projection_volumes,
    )

    findings: list[Finding] = []
    for pattern in patterns:
        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.N_PLUS_ONE,
            severity=pattern.severity,
            file_path=pattern.file_path,
            line_number=pattern.line_number,
            details_json=pattern.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        # Add remediation recommendation
        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Eager-load the related entities for child query '{pattern.child_pattern}' "
                f"from parent query '{pattern.parent_pattern}' using selectinload() or joinedload() "
                f"to eliminate {pattern.occurrence_count} individual round-trips."
            ),
            suggested_code=(
                "# SQLAlchemy eager loading example:\n"
                "# from sqlalchemy.orm import selectinload\n"
                "# stmt = select(ParentModel).options(selectinload(ParentModel.child_relation))\n"
                "# results = await session.scalars(stmt)"
            ),
        )
        db.add(recommendation)
        findings.append(finding)

    if auto_commit:
        await db.commit()

    return findings
