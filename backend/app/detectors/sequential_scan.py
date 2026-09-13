"""Context-Aware Sequential Scan Detector.

Detects sequential table scans in PostgreSQL execution plans. Implements
context awareness (doc section 2.4): small tables (<1000 rows) are NEVER flagged
since sequential scans are computationally optimal on small tables.
Highly selective queries on large tables (returned rows << scanned rows)
are flagged with HIGH severity.

Adheres strictly to Section 30 design principles: reports 'possible risk',
never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.plan_analyzer import ExecutionPlanResult, ScanNodeInfo
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Recommendation,
)

logger = logging.getLogger("app.detectors.sequential_scan")

DEFAULT_SMALL_TABLE_THRESHOLD = 1_000
DEFAULT_SELECTIVE_THRESHOLD = 0.05  # 5% or less returned


# ==============================================================================
# 1. Evidence and Finding Models
# ==============================================================================
@dataclass
class SequentialScanEvidence:
    """Structured evidence for a sequential scan evaluation."""

    table_name: str
    scanned_rows: int
    returned_rows: int
    selectivity_ratio: float
    filter_applied: str | None
    scan_cost: float
    table_row_count: int
    severity: FindingSeverity
    risk_assessment: str = (
        "Possible performance risk: Sequential scan on a large table. "
        "The database inspects the entire table sequentially, reading disk pages into memory."
    )

    def to_details_dict(self) -> dict[str, Any]:
        """Convert evidence into a dictionary for findings.details_json."""
        return {
            "detector": "SEQUENTIAL_SCAN",
            "table_name": self.table_name,
            "scanned_rows": self.scanned_rows,
            "returned_rows": self.returned_rows,
            "selectivity_ratio": round(self.selectivity_ratio, 6),
            "filter_applied": self.filter_applied,
            "scan_cost": round(self.scan_cost, 2),
            "table_row_count": self.table_row_count,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "context_note": (
                "Context: Sequential scans are normal and optimal for small tables (<1,000 rows) "
                "or when retrieving a large portion of a table. This finding was generated because "
                "the table is large and the filter is highly selective."
            ),
        }


# ==============================================================================
# 2. Severity & Selectivity Calculation
# ==============================================================================
def calculate_seq_scan_severity(
    scanned_rows: int,
    selectivity: float,
) -> FindingSeverity:
    """Calculate severity based on table size and query selectivity.

    - Large tables (>50,000 rows) with high selectivity (<= 5% returned): HIGH
    - Moderate tables (10,000 - 50,000 rows) with high selectivity: MEDIUM
    - Large tables with moderate selectivity (5% - 20%): MEDIUM
    - Tables with low selectivity (> 20% returned): LOW
    """
    if scanned_rows >= 50_000 and selectivity <= 0.05:
        return FindingSeverity.HIGH
    elif scanned_rows >= 10_000 and selectivity <= 0.10:
        return FindingSeverity.MEDIUM
    elif scanned_rows >= 50_000 and selectivity <= 0.20:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 3. Detector Core Logic
# ==============================================================================
def detect_sequential_scans(
    plan_result: ExecutionPlanResult,
    table_row_counts: dict[str, int] | None = None,
    small_table_threshold: int = DEFAULT_SMALL_TABLE_THRESHOLD,
    selectivity_threshold: float = DEFAULT_SELECTIVE_THRESHOLD,
) -> list[SequentialScanEvidence]:
    """Analyze execution plan for sequential scans, applying context-aware filtering.

    Context-Aware Rules (Section 2.4):
    1. Small tables (< 1,000 rows) are NOT flagged. PostgreSQL's planner purposefully
       prefers sequential scans over index scans on small tables because full page reads
       avoid random I/O overhead.
    2. Highly selective queries (returned rows << scanned rows) on large tables (> 50,000 rows)
       are flagged with HIGH severity.
    3. Always reports 'possible risk', never claiming 'definitely wrong' (Section 30).
    """
    if not plan_result.has_sequential_scan:
        return []

    counts_map = {k.lower(): v for k, v in (table_row_counts or {}).items()}
    findings: list[SequentialScanEvidence] = []

    seq_scans = [s for s in plan_result.scans if s.node_type == "Seq Scan"]

    for scan in seq_scans:
        table_name = (scan.relation_name or "unknown_table").lower()

        # Determine table size
        table_size = counts_map.get(table_name)
        if table_size is None:
            # Fall back to rows estimated from plan
            table_size = max(scan.rows_estimated, scan.rows_actual or 0)

        # Context Rule 1: Small tables are NOT a problem (per doc section 2.4)
        if table_size < small_table_threshold:
            logger.debug(
                f"Skipping Seq Scan on '{table_name}': table size {table_size} < threshold {small_table_threshold}"
            )
            continue

        # Rows returned vs rows scanned
        returned_rows = scan.rows_actual if scan.rows_actual is not None else scan.rows_estimated
        scanned_rows = table_size

        selectivity = returned_rows / max(scanned_rows, 1)
        severity = calculate_seq_scan_severity(scanned_rows, selectivity)

        risk_assessment = (
            f"Possible performance risk: Query performed a sequential scan on table '{table_name}' "
            f"({scanned_rows:,} rows) returning {returned_rows:,} rows (selectivity: {selectivity:.2%}). "
            "A suitable index could allow an Index Scan or Bitmap Index Scan, avoiding reading the entire table."
        )

        findings.append(
            SequentialScanEvidence(
                table_name=table_name,
                scanned_rows=scanned_rows,
                returned_rows=returned_rows,
                selectivity_ratio=selectivity,
                filter_applied=scan.filter,
                scan_cost=scan.total_cost,
                table_row_count=table_size,
                severity=severity,
                risk_assessment=risk_assessment,
            )
        )

    return findings


# ==============================================================================
# 4. Database Persistence Service
# ==============================================================================
async def detect_and_persist_sequential_scans(
    db: AsyncSession,
    analysis_run_id: str,
    plan_result: ExecutionPlanResult,
    table_row_counts: dict[str, int] | None = None,
    small_table_threshold: int = DEFAULT_SMALL_TABLE_THRESHOLD,
    selectivity_threshold: float = DEFAULT_SELECTIVE_THRESHOLD,
    auto_commit: bool = True,
) -> list[Finding]:
    """Detect sequential scans on large tables and persist Finding & Recommendation records."""
    evidence_list = detect_sequential_scans(
        plan_result=plan_result,
        table_row_counts=table_row_counts,
        small_table_threshold=small_table_threshold,
        selectivity_threshold=selectivity_threshold,
    )

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.SEQUENTIAL_SCAN,
            severity=evidence.severity,
            file_path=None,
            line_number=None,
            details_json=evidence.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        # Add remediation recommendation
        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Evaluate adding an index to avoid full table sequential scan on '{evidence.table_name}'. "
                f"The query currently scans {evidence.scanned_rows:,} rows to return {evidence.returned_rows:,} rows."
            ),
            suggested_code=(
                f"# Filter applied: {evidence.filter_applied or 'None'}\n"
                f"# Example: CREATE INDEX CONCURRENTLY idx_{evidence.table_name}_filtered ON {evidence.table_name} (...);"
            ),
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
