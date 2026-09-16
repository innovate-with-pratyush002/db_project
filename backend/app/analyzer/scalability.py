"""Scalability Risk Analyzer & Asymptotic Growth Projection Engine.

Evaluates query scalability risk based on:
1. Current table cardinality (row count).
2. Execution plan characteristics (scan type, estimated cost, rows scanned).
3. Query execution frequency.
4. Index presence/absence on filter and join keys.

Adheres strictly to core project design requirements:
- Doc section 15: Distinguishes between 'current measured performance' and 'projected scalability risk'
  as two separate fields.
- Doc section 2.4 & 15: Recognizes that Seq Scans on small tables (<1,000 rows) are optimal and LOW risk.
- Doc section 30: Uses non-deterministic, probabilistic phrasing ('may', 'could', 'risk', 'potential impact'),
  never claiming guaranteed future outcomes.
"""

from __future__ import annotations

import enum
import logging
from dataclasses import dataclass, field
from typing import Any

from app.analyzer.plan_analyzer import ExecutionPlanResult

logger = logging.getLogger("app.analyzer.scalability")

DEFAULT_SMALL_TABLE_THRESHOLD = 1_000
DEFAULT_LARGE_TABLE_THRESHOLD = 50_000
DEFAULT_HIGH_FREQUENCY_THRESHOLD = 10.0


# ==============================================================================
# 1. Enums and Data Models
# ==============================================================================
class ScalabilityRiskLevel(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass
class MeasuredPerformance:
    """Current measured or planner-estimated performance metrics on existing data."""

    execution_time_ms: float | None
    estimated_cost: float
    scan_type: str
    table_cardinality: int
    query_frequency: float
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_time_ms": round(self.execution_time_ms, 3) if self.execution_time_ms is not None else None,
            "estimated_cost": round(self.estimated_cost, 2),
            "scan_type": self.scan_type,
            "table_cardinality": self.table_cardinality,
            "query_frequency": round(self.query_frequency, 2),
            "summary": self.summary,
        }


@dataclass
class ProjectedScalabilityRisk:
    """Projected scalability risk and asymptotic growth behavior at future data scales."""

    risk_level: ScalabilityRiskLevel
    risk_score: int  # 0 to 100
    complexity_class: str  # e.g., O(1), O(log N), O(N), O(N * M)
    risk_factors: list[str] = field(default_factory=list)
    projection_summary: str = ""
    projections_at_scale: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
            "complexity_class": self.complexity_class,
            "risk_factors": self.risk_factors,
            "projection_summary": self.projection_summary,
            "projections_at_scale": self.projections_at_scale,
        }


@dataclass
class ScalabilityAnalysisResult:
    """Complete scalability evaluation separating measured performance from projected risk."""

    table_name: str
    current_measured_performance: MeasuredPerformance
    projected_scalability_risk: ProjectedScalabilityRisk
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "table_name": self.table_name,
            "current_measured_performance": self.current_measured_performance.to_dict(),
            "projected_scalability_risk": self.projected_scalability_risk.to_dict(),
            "recommendations": self.recommendations,
        }


# ==============================================================================
# 2. Scale Projection Helper
# ==============================================================================
def compute_asymptotic_projections(
    current_cardinality: int,
    current_cost: float,
    complexity_class: str,
    multipliers: tuple[int, ...] = (10, 100),
) -> list[dict[str, Any]]:
    """Estimate planner cost growth at future dataset scales based on complexity class."""
    projections: list[dict[str, Any]] = []
    base_rows = max(1, current_cardinality)
    base_cost = max(1.0, current_cost)

    for factor in multipliers:
        projected_rows = base_rows * factor
        if complexity_class == "O(1)":
            projected_cost = base_cost
        elif complexity_class == "O(log N)":
            import math
            log_growth = math.log2(projected_rows) / max(1.0, math.log2(base_rows))
            projected_cost = base_cost * log_growth
        elif complexity_class == "O(N)":
            projected_cost = base_cost * factor
        elif complexity_class == "O(N log N)":
            import math
            nlogn_growth = (projected_rows * math.log2(projected_rows)) / max(
                1.0, (base_rows * math.log2(base_rows))
            )
            projected_cost = base_cost * nlogn_growth
        elif "O(N" in complexity_class:
            projected_cost = base_cost * (factor**2)
        else:
            projected_cost = base_cost * factor

        projections.append(
            {
                "scale_factor": f"{factor}x",
                "projected_rows": projected_rows,
                "projected_cost": round(projected_cost, 2),
                "potential_impact": (
                    f"At {factor}x data volume ({projected_rows:,} rows), query cost may scale "
                    f"to approximately {round(projected_cost, 1)} under {complexity_class} complexity."
                ),
            }
        )
    return projections


# ==============================================================================
# 3. Rule-Based Scoring Matrix Engine
# ==============================================================================
def evaluate_scalability(
    table_cardinality: int,
    execution_plan: ExecutionPlanResult | dict[str, Any] | None = None,
    scan_type: str | None = None,
    estimated_cost: float | None = None,
    query_frequency: float = 1.0,
    index_present: bool = False,
    selectivity: float | None = None,
    current_execution_time_ms: float | None = None,
    table_name: str = "table",
) -> ScalabilityAnalysisResult:
    """Calculate scalability risk score and return separate measured and projected fields.

    Args:
        table_cardinality: Current row count of the target table.
        execution_plan: Optional ExecutionPlanResult or plan dictionary.
        scan_type: Scan strategy (e.g. 'Seq Scan', 'Index Scan'). Inferred from plan if omitted.
        estimated_cost: Planner cost estimate. Inferred from plan if omitted.
        query_frequency: Query execution frequency (executions / sec or sample frequency).
        index_present: Whether an index covers the relevant filter / join columns.
        selectivity: Ratio of returned rows to total rows (0.0 to 1.0). Inferred if possible.
        current_execution_time_ms: Actual measured runtime in milliseconds if available.
        table_name: Name of the relation being evaluated.

    Returns:
        ScalabilityAnalysisResult containing current_measured_performance and projected_scalability_risk.
    """
    # 1. Normalize execution plan inputs
    resolved_scan_type = scan_type
    resolved_cost = estimated_cost
    resolved_exec_time = current_execution_time_ms
    plan_estimated_rows: int | None = None

    if isinstance(execution_plan, ExecutionPlanResult):
        if resolved_scan_type is None and execution_plan.scans:
            resolved_scan_type = execution_plan.scans[0].node_type
        if resolved_cost is None:
            resolved_cost = execution_plan.total_cost
        if resolved_exec_time is None and execution_plan.execution_time_ms is not None:
            resolved_exec_time = execution_plan.execution_time_ms
        if execution_plan.scans:
            plan_estimated_rows = execution_plan.scans[0].rows_estimated
    elif isinstance(execution_plan, dict):
        if resolved_scan_type is None:
            resolved_scan_type = execution_plan.get("scan_type") or execution_plan.get("Node Type")
        if resolved_cost is None:
            resolved_cost = float(execution_plan.get("total_cost") or execution_plan.get("Total Cost") or 0.0)
        if resolved_exec_time is None:
            resolved_exec_time = execution_plan.get("execution_time_ms")
        plan_estimated_rows = execution_plan.get("estimated_rows") or execution_plan.get("Plan Rows")

    # Fallbacks for defaults
    resolved_scan_type = resolved_scan_type or "Seq Scan"
    resolved_cost = float(resolved_cost if resolved_cost is not None else 0.0)

    # 2. Derive selectivity if not provided
    if selectivity is None:
        if plan_estimated_rows is not None and table_cardinality > 0:
            selectivity = min(1.0, max(0.0, plan_estimated_rows / table_cardinality))
        else:
            selectivity = 0.01 if index_present else 0.10

    # Clean scan type string
    is_seq_scan = "seq" in resolved_scan_type.lower()
    is_index_scan = any(
        kw in resolved_scan_type.lower() for kw in ("index", "bitmap index", "index only")
    )

    # 3. Rule-based scoring matrix
    risk_factors: list[str] = []
    recommendations: list[str] = []
    complexity_class = "O(N)" if is_seq_scan else ("O(log N)" if is_index_scan else "O(N)")

    # Rule 1: Small table rule (Doc Section 2.4 / 15)
    # Sequential scan is normal and optimal on small tables (<1,000 rows).
    if table_cardinality < DEFAULT_SMALL_TABLE_THRESHOLD:
        risk_level = ScalabilityRiskLevel.LOW
        risk_score = 15
        risk_factors.append(
            f"Table cardinality ({table_cardinality:,} rows) is below the small-table threshold "
            f"({DEFAULT_SMALL_TABLE_THRESHOLD:,} rows). Sequential scans are computationally optimal "
            "as pages easily reside in shared buffer cache."
        )
        projection_summary = (
            f"Low projected scalability risk: Table '{table_name}' is currently small ({table_cardinality:,} rows). "
            f"The current {resolved_scan_type} incurs minimal page reads. If table volume grows beyond "
            f"{DEFAULT_SMALL_TABLE_THRESHOLD:,} rows, index coverage may become advisable."
        )

    # Rule 2: Large table with Seq Scan (Doc Section 2.4 / 15)
    elif is_seq_scan and table_cardinality >= DEFAULT_LARGE_TABLE_THRESHOLD:
        complexity_class = "O(N)"
        if not index_present and selectivity <= 0.05:
            # Highly selective query doing full table scan on large table -> HIGH risk
            risk_level = ScalabilityRiskLevel.HIGH
            risk_score = 90 if query_frequency >= DEFAULT_HIGH_FREQUENCY_THRESHOLD else 85
            risk_factors.append(
                f"Sequential scan on large table '{table_name}' ({table_cardinality:,} rows) "
                f"evaluating a highly selective predicate ({selectivity * 100:.1f}% rows matched) without an index."
            )
            if query_frequency >= DEFAULT_HIGH_FREQUENCY_THRESHOLD:
                risk_factors.append(
                    f"High query frequency ({query_frequency:.1f} req/s) compounds sequential scan resource consumption."
                )
            projection_summary = (
                f"High projected scalability risk: Query performs an unindexed sequential scan on "
                f"'{table_name}' ({table_cardinality:,} rows). Under O(N) complexity, data volume growth "
                "could cause significant I/O pressure, cache thrashing, and increased query latency."
            )
            recommendations.append(
                f"Create an index on the filter/join columns of '{table_name}' to enable O(log N) index lookups."
            )
        elif not index_present and selectivity > 0.20:
            # Non-selective query on large table -> MEDIUM risk
            risk_level = ScalabilityRiskLevel.MEDIUM
            risk_score = 60
            risk_factors.append(
                f"Sequential scan on large table '{table_name}' ({table_cardinality:,} rows) "
                f"retrieving a large fraction of the table ({selectivity * 100:.1f}% selectivity)."
            )
            projection_summary = (
                f"Medium projected scalability risk: Query accesses a significant portion of table '{table_name}'. "
                "While PostgreSQL planners may naturally choose sequential scan over random index reads for bulk access, "
                "concurrent executions could create substantial disk bandwidth contention as data grows."
            )
            recommendations.append(
                f"Consider adding restrictive filters, pagination (LIMIT/OFFSET), or partitioning table '{table_name}'."
            )
        else:
            # Moderate selectivity on large table
            risk_level = ScalabilityRiskLevel.HIGH if query_frequency >= 5.0 else ScalabilityRiskLevel.MEDIUM
            risk_score = 75 if risk_level == ScalabilityRiskLevel.HIGH else 65
            risk_factors.append(
                f"Sequential scan on large table '{table_name}' with moderate selectivity ({selectivity * 100:.1f}%)."
            )
            projection_summary = (
                f"{risk_level.value.capitalize()} projected scalability risk: Table scan on '{table_name}' "
                "scales linearly with row count. As cardinality expands, latency and buffer eviction risks may increase."
            )
            if not index_present:
                recommendations.append(f"Evaluate whether an index on '{table_name}' would improve scan selectivity.")

    # Rule 3: Medium table with Seq Scan (1,000 <= cardinality < 50,000)
    elif is_seq_scan:
        complexity_class = "O(N)"
        if not index_present and selectivity <= 0.05:
            if query_frequency >= 20.0:
                risk_level = ScalabilityRiskLevel.HIGH
                risk_score = 75
                risk_factors.append(
                    f"Frequent executions ({query_frequency:.1f} req/s) with selective sequential scan "
                    f"on '{table_name}' ({table_cardinality:,} rows)."
                )
            else:
                risk_level = ScalabilityRiskLevel.MEDIUM
                risk_score = 55
                risk_factors.append(
                    f"Selective query on moderate table '{table_name}' ({table_cardinality:,} rows) "
                    "without index coverage."
                )
            projection_summary = (
                f"{risk_level.value.capitalize()} projected scalability risk: Sequential scan currently operates "
                f"on {table_cardinality:,} rows. As the table grows toward enterprise volume, linear O(N) cost "
                "may lead to elevated CPU and buffer contention."
            )
            recommendations.append(f"Add an index to support selective lookups on '{table_name}'.")
        else:
            risk_level = ScalabilityRiskLevel.LOW if query_frequency < 5.0 else ScalabilityRiskLevel.MEDIUM
            risk_score = 30 if risk_level == ScalabilityRiskLevel.LOW else 45
            risk_factors.append(
                f"Sequential scan on moderate table '{table_name}' ({table_cardinality:,} rows) "
                f"with {selectivity * 100:.1f}% selectivity."
            )
            projection_summary = (
                f"{risk_level.value.capitalize()} projected scalability risk: Current table size presents manageable "
                "scan costs, but growth may eventually warrant index evaluation or pagination."
            )

    # Rule 4: Index Scan (Index Scan, Index Only Scan, Bitmap Scan)
    elif is_index_scan:
        complexity_class = "O(log N)"
        if table_cardinality >= 1_000_000 and query_frequency >= 50.0 and not index_present:
            risk_level = ScalabilityRiskLevel.MEDIUM
            risk_score = 50
            risk_factors.append(
                f"High-frequency index scan on very large table '{table_name}' ({table_cardinality:,} rows). "
                "Non-covering index lookups may cause random I/O page faults if working set exceeds cache."
            )
            projection_summary = (
                f"Medium projected scalability risk: While index lookups scale logarithmically O(log N), "
                f"extremely high throughput ({query_frequency:.1f} req/s) on massive tables could result in "
                "random disk I/O bottlenecks if table pages fall out of shared_buffers."
            )
            recommendations.append(
                f"Consider an Index-Only Scan (covering index with INCLUDE clause) for table '{table_name}'."
            )
        else:
            risk_level = ScalabilityRiskLevel.LOW
            risk_score = 20
            risk_factors.append(
                f"Query utilizes an index scan ({resolved_scan_type}) with logarithmic O(log N) lookup complexity."
            )
            projection_summary = (
                f"Low projected scalability risk: Index access on table '{table_name}' scales efficiently. "
                "Performance is expected to remain stable across data volume increases, provided index maintenance "
                "and cache hit ratios remain healthy."
            )

    # Rule 5: Fallback / other scan types
    else:
        risk_level = ScalabilityRiskLevel.LOW if table_cardinality < 5000 else ScalabilityRiskLevel.MEDIUM
        risk_score = 25 if risk_level == ScalabilityRiskLevel.LOW else 50
        projection_summary = (
            f"{risk_level.value.capitalize()} projected scalability risk: Execution plan utilizes {resolved_scan_type} "
            f"on table '{table_name}' with estimated cost {resolved_cost:.1f}."
        )

    # 4. Construct Two Separate Fields (Doc section 15 requirement)
    # Field A: Current Measured Performance
    time_desc = f"{resolved_exec_time:.2f}ms" if resolved_exec_time is not None else "telemetry not measured"
    current_summary = (
        f"Currently executing with {resolved_scan_type} on {table_cardinality:,} rows "
        f"(estimated cost: {resolved_cost:.2f}, runtime: {time_desc}, frequency: {query_frequency:.1f} req/s). "
        f"Current operational performance is {'acceptable' if risk_level != ScalabilityRiskLevel.HIGH else 'concerning'}."
    )
    measured_perf = MeasuredPerformance(
        execution_time_ms=resolved_exec_time,
        estimated_cost=resolved_cost,
        scan_type=resolved_scan_type,
        table_cardinality=table_cardinality,
        query_frequency=query_frequency,
        summary=current_summary,
    )

    # Field B: Projected Scalability Risk
    projections = compute_asymptotic_projections(
        current_cardinality=table_cardinality,
        current_cost=resolved_cost,
        complexity_class=complexity_class,
        multipliers=(10, 100),
    )

    projected_risk = ProjectedScalabilityRisk(
        risk_level=risk_level,
        risk_score=risk_score,
        complexity_class=complexity_class,
        risk_factors=risk_factors,
        projection_summary=projection_summary,
        projections_at_scale=projections,
    )

    return ScalabilityAnalysisResult(
        table_name=table_name,
        current_measured_performance=measured_perf,
        projected_scalability_risk=projected_risk,
        recommendations=recommendations,
    )
