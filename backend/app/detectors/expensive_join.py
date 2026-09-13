"""Expensive Join Detector.

Analyzes execution plans for inefficient join strategies, such as:
- Nested Loop joins with high row counts or high cost.
- Cartesian product joins (joins lacking an ON or WHERE condition).
- Complex cascading queries with multiple high-cost joins (>=3 joins).

Adheres strictly to Section 30 design principles: reports 'possible risk',
never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.analyzer.plan_analyzer import ExecutionPlanResult
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Recommendation,
)

logger = logging.getLogger("app.detectors.expensive_join")

DEFAULT_COST_THRESHOLD = 5_000.0
DEFAULT_LARGE_ROWS_THRESHOLD = 10_000
DEFAULT_MULTIPLE_JOINS_THRESHOLD = 3


# ==============================================================================
# 1. Evidence Data Model
# ==============================================================================
@dataclass
class ExpensiveJoinEvidence:
    """Structured evidence for an expensive join evaluation."""

    query: str
    join_count: int
    joins: list[dict[str, Any]]
    total_join_cost: float
    has_nested_loop_on_large_table: bool
    has_cartesian_product: bool
    severity: FindingSeverity
    risk_assessment: str
    remediation_suggestion: str

    def to_details_dict(self) -> dict[str, Any]:
        """Convert evidence into a dictionary for findings.details_json."""
        return {
            "detector": "EXPENSIVE_JOIN",
            "query": self.query,
            "join_count": self.join_count,
            "joins": self.joins,
            "total_join_cost": round(self.total_join_cost, 2),
            "has_nested_loop_on_large_table": self.has_nested_loop_on_large_table,
            "has_cartesian_product": self.has_cartesian_product,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "remediation_suggestion": self.remediation_suggestion,
            "context_note": (
                "Possible risk: The query planner selected a high-cost join strategy. "
                "Evaluate whether adding indexes on join keys, updating table statistics (ANALYZE), "
                "or adjusting work_mem would allow a more efficient Hash Join or Merge Join."
            ),
        }


# ==============================================================================
# 2. Severity Calculation
# ==============================================================================
def calculate_expensive_join_severity(
    total_cost: float,
    has_large_nested_loop: bool,
    has_cartesian_product: bool,
    join_count: int,
) -> FindingSeverity:
    """Calculate severity based on join cost and inefficiency indicators."""
    if has_cartesian_product or total_cost >= 50_000.0 or (has_large_nested_loop and total_cost >= 20_000.0):
        return FindingSeverity.HIGH
    elif has_large_nested_loop or total_cost >= 5_000.0 or join_count >= 4:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 3. Detector Core Logic
# ==============================================================================
def detect_expensive_joins(
    plan_result: ExecutionPlanResult,
    cost_threshold: float = DEFAULT_COST_THRESHOLD,
    large_rows_threshold: int = DEFAULT_LARGE_ROWS_THRESHOLD,
    multiple_joins_threshold: int = DEFAULT_MULTIPLE_JOINS_THRESHOLD,
) -> list[ExpensiveJoinEvidence]:
    """Analyze execution plan for inefficient or high-overhead join operations.

    Triggers when:
    1. A Nested Loop join is performed with large estimated rows (>= 10,000) or high cost.
    2. A Cartesian product join is detected (join without an ON/Filter condition).
    3. Multiple joins (>= 3) cumulative cost exceeds cost_threshold.
    """
    raw_plan = plan_result.raw_plan
    if not raw_plan:
        return []

    root_plan = raw_plan.get("Plan", {})
    if not root_plan:
        return []

    join_nodes: list[dict[str, Any]] = []

    def walk(node: dict[str, Any]) -> None:
        ntype = str(node.get("Node Type", ""))
        if "Join" in ntype or ntype in ("Nested Loop", "Hash Join", "Merge Join"):
            cond = node.get("Hash Cond") or node.get("Join Filter") or node.get("Merge Cond")
            join_nodes.append(
                {
                    "node_type": ntype,
                    "condition": cond,
                    "total_cost": float(node.get("Total Cost", 0.0)),
                    "startup_cost": float(node.get("Startup Cost", 0.0)),
                    "plan_rows": int(node.get("Plan Rows", 0)),
                    "actual_rows": node.get("Actual Rows"),
                }
            )

        for child in node.get("Plans", []):
            if isinstance(child, dict):
                walk(child)

    walk(root_plan)

    if not join_nodes:
        return []

    join_count = len(join_nodes)
    total_join_cost = sum(j["total_cost"] for j in join_nodes)

    has_nested_loop_on_large_table = False
    has_cartesian_product = False

    for j in join_nodes:
        if j["node_type"] == "Nested Loop":
            if j["plan_rows"] >= large_rows_threshold or j["total_cost"] >= cost_threshold:
                has_nested_loop_on_large_table = True
            if not j["condition"]:
                has_cartesian_product = True

    # Decide if an EXPENSIVE_JOIN finding should be generated
    is_expensive = (
        has_nested_loop_on_large_table
        or has_cartesian_product
        or (join_count >= multiple_joins_threshold and total_join_cost >= cost_threshold)
        or total_join_cost >= (cost_threshold * 2)
    )

    if not is_expensive:
        return []

    severity = calculate_expensive_join_severity(
        total_cost=total_join_cost,
        has_large_nested_loop=has_nested_loop_on_large_table,
        has_cartesian_product=has_cartesian_product,
        join_count=join_count,
    )

    reasons: list[str] = []
    if has_cartesian_product:
        reasons.append("Unconstrained Cartesian product (Nested Loop without join filter)")
    if has_nested_loop_on_large_table:
        reasons.append(f"Nested Loop join operating over {large_rows_threshold:,}+ rows")
    if join_count >= multiple_joins_threshold:
        reasons.append(f"Cascading sequence of {join_count} relational joins (cumulative cost: {total_join_cost:,.1f})")

    risk_assessment = (
        f"Possible performance risk: {' and '.join(reasons)}. "
        "High-cost joins can lead to significant query latency and excessive buffer cache churn."
    )

    remediation = (
        "1. Verify foreign key index presence on both sides of join conditions.\n"
        "2. Run ANALYZE on joined tables to ensure the planner has up-to-date cardinality statistics.\n"
        "3. Consider increasing work_mem if hash joins are spilling to disk."
    )

    evidence = ExpensiveJoinEvidence(
        query=plan_result.query,
        join_count=join_count,
        joins=join_nodes,
        total_join_cost=total_join_cost,
        has_nested_loop_on_large_table=has_nested_loop_on_large_table,
        has_cartesian_product=has_cartesian_product,
        severity=severity,
        risk_assessment=risk_assessment,
        remediation_suggestion=remediation,
    )

    return [evidence]


# ==============================================================================
# 4. Database Persistence Service
# ==============================================================================
async def detect_and_persist_expensive_joins(
    db: AsyncSession,
    analysis_run_id: str,
    plan_result: ExecutionPlanResult,
    cost_threshold: float = DEFAULT_COST_THRESHOLD,
    large_rows_threshold: int = DEFAULT_LARGE_ROWS_THRESHOLD,
    multiple_joins_threshold: int = DEFAULT_MULTIPLE_JOINS_THRESHOLD,
    auto_commit: bool = True,
) -> list[Finding]:
    """Detect expensive joins and persist Finding & Recommendation records into analyzer DB."""
    evidence_list = detect_expensive_joins(
        plan_result=plan_result,
        cost_threshold=cost_threshold,
        large_rows_threshold=large_rows_threshold,
        multiple_joins_threshold=multiple_joins_threshold,
    )

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.EXPENSIVE_JOIN,
            severity=evidence.severity,
            file_path=None,
            line_number=None,
            details_json=evidence.to_details_dict(),
        )
        db.add(finding)
        await db.flush()

        recommendation = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding.id,
            recommendation_text=(
                f"Optimize {evidence.join_count} relational joins (cost {evidence.total_join_cost:,.0f}). "
                "Ensure indexes exist on all join columns to prevent nested loop table scans."
            ),
            suggested_code=evidence.remediation_suggestion,
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
