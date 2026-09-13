"""Excessive Data Fetch Detector (SELECT * and Wide Table Retrieval).

Parses SQL statements via AST (sqlglot) to detect `SELECT *` patterns.
Flags queries that fetch all columns on wide tables (many columns) or retrieve
excessive row counts without limit, which causes unnecessary network I/O,
memory bloat, and serialization overhead.

Adheres strictly to Section 30 design principles: reports 'possible risk',
never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Sequence

from sqlalchemy.ext.asyncio import AsyncSession
import sqlglot
from sqlglot import exp

from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Recommendation,
)

logger = logging.getLogger("app.detectors.excessive_fetch")

DEFAULT_COLUMN_COUNT_THRESHOLD = 15
DEFAULT_EXCESSIVE_ROWS_THRESHOLD = 1_000


# ==============================================================================
# 1. Evidence Data Model
# ==============================================================================
@dataclass
class ExcessiveFetchEvidence:
    """Structured evidence for an excessive data fetch evaluation."""

    query: str
    has_star_select: bool
    table_name: str | None
    column_count: int | None
    rows_returned: int | None
    has_limit_clause: bool
    limit_value: int | None
    severity: FindingSeverity
    risk_assessment: str
    remediation_suggestion: str

    def to_details_dict(self) -> dict[str, Any]:
        """Convert evidence into a dictionary for findings.details_json."""
        return {
            "detector": "EXCESSIVE_FETCH",
            "query": self.query,
            "has_star_select": self.has_star_select,
            "table_name": self.table_name,
            "column_count": self.column_count,
            "rows_returned": self.rows_returned,
            "has_limit_clause": self.has_limit_clause,
            "limit_value": self.limit_value,
            "severity": self.severity.value,
            "risk_assessment": self.risk_assessment,
            "remediation_suggestion": self.remediation_suggestion,
            "context_note": (
                "Possible risk: Fetching all table columns (`SELECT *`) transfers unused columns, "
                "inflates Python object allocation, and prevents PostgreSQL from utilizing Index-Only Scans."
            ),
        }


# ==============================================================================
# 2. AST Parsing & Helpers
# ==============================================================================
def inspect_query_fetch(sql: str) -> dict[str, Any]:
    """Inspect query AST for SELECT * expressions, target tables, and LIMIT clauses."""
    if not sql or not sql.strip():
        return {"has_star": False, "has_limit": False, "limit_val": None, "tables": []}

    try:
        parsed = sqlglot.parse_one(sql.strip(), read="postgres")
    except Exception as exc:
        logger.debug(f"sqlglot parse error in inspect_query_fetch: {exc}")
        return {"has_star": False, "has_limit": False, "limit_val": None, "tables": []}

    if not isinstance(parsed, exp.Select):
        return {"has_star": False, "has_limit": False, "limit_val": None, "tables": []}

    # Detect * or table.*
    has_star = any(
        isinstance(expr, exp.Star) or any(isinstance(n, exp.Star) for n in expr.walk())
        for expr in parsed.expressions
    )

    limit_clause = parsed.args.get("limit")
    has_limit = limit_clause is not None
    limit_val: int | None = None
    if has_limit and limit_clause.expression:
        try:
            limit_val = int(str(limit_clause.expression))
        except (ValueError, TypeError):
            pass

    tables = [t.name.lower() for t in parsed.find_all(exp.Table) if t.name]

    return {
        "has_star": has_star,
        "has_limit": has_limit,
        "limit_val": limit_val,
        "tables": tables,
    }


def calculate_excessive_fetch_severity(
    column_count: int | None,
    rows_returned: int | None,
) -> FindingSeverity:
    """Calculate severity based on width and row count."""
    cols = column_count or 0
    rows = rows_returned or 0

    if rows >= 10_000 or cols >= 30:
        return FindingSeverity.HIGH
    elif rows >= 1_000 or cols >= 15:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 3. Detector Core Logic
# ==============================================================================
def detect_excessive_fetch(
    query: str,
    column_counts: dict[str, int] | None = None,
    rows_returned: int | None = None,
    column_threshold: int = DEFAULT_COLUMN_COUNT_THRESHOLD,
    rows_threshold: int = DEFAULT_EXCESSIVE_ROWS_THRESHOLD,
) -> list[ExcessiveFetchEvidence]:
    """Detect queries performing SELECT * on wide tables or with excessive row retrieval.

    Args:
        query: Raw SQL query to inspect.
        column_counts: Optional mapping of table_name -> total number of columns in schema.
        rows_returned: Optional actual or estimated row count returned by query.
        column_threshold: Threshold above which a table is considered wide (default 15).
        rows_threshold: Threshold above which row volume is considered excessive (default 1000).

    Returns:
        List of ExcessiveFetchEvidence if the query exhibits excessive fetch risk.
    """
    info = inspect_query_fetch(query)
    if not info["has_star"]:
        return []

    tables = info["tables"]
    primary_table = tables[0] if tables else None

    counts_map = {k.lower(): v for k, v in (column_counts or {}).items()}
    col_count: int | None = None
    if primary_table:
        col_count = counts_map.get(primary_table)

    is_wide_table = col_count is not None and col_count >= column_threshold
    is_excessive_rows = rows_returned is not None and rows_returned >= rows_threshold
    lacks_limit_on_unbounded_query = not info["has_limit"] and (
        is_wide_table or (rows_returned is not None and rows_returned > 500)
    )

    # Flag only if wide table or excessive rows or unbounded query
    if not (is_wide_table or is_excessive_rows or lacks_limit_on_unbounded_query):
        return []

    severity = calculate_excessive_fetch_severity(col_count, rows_returned)

    reasons: list[str] = []
    if is_wide_table:
        reasons.append(f"table '{primary_table}' has {col_count} columns")
    if is_excessive_rows:
        reasons.append(f"query retrieves {rows_returned:,} rows")
    if not info["has_limit"]:
        reasons.append("no LIMIT clause is specified")

    risk_assessment = (
        f"Possible performance risk: Query executes `SELECT *` while {', and '.join(reasons)}. "
        "Transferring unnecessary columns increases payload serialization latency and prevents Index-Only Scans."
    )

    remediation = (
        f"Specify only the exact columns required (e.g. `SELECT id, name FROM {primary_table or 'table'}`) "
        "rather than using `SELECT *`."
    )

    evidence = ExcessiveFetchEvidence(
        query=query,
        has_star_select=True,
        table_name=primary_table,
        column_count=col_count,
        rows_returned=rows_returned,
        has_limit_clause=info["has_limit"],
        limit_value=info["limit_val"],
        severity=severity,
        risk_assessment=risk_assessment,
        remediation_suggestion=remediation,
    )

    return [evidence]


# ==============================================================================
# 4. Database Persistence Service
# ==============================================================================
async def detect_and_persist_excessive_fetch(
    db: AsyncSession,
    analysis_run_id: str,
    query: str,
    column_counts: dict[str, int] | None = None,
    rows_returned: int | None = None,
    column_threshold: int = DEFAULT_COLUMN_COUNT_THRESHOLD,
    rows_threshold: int = DEFAULT_EXCESSIVE_ROWS_THRESHOLD,
    auto_commit: bool = True,
) -> list[Finding]:
    """Inspect query for excessive data fetch and persist Finding & Recommendation records."""
    evidence_list = detect_excessive_fetch(
        query=query,
        column_counts=column_counts,
        rows_returned=rows_returned,
        column_threshold=column_threshold,
        rows_threshold=rows_threshold,
    )

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.EXCESSIVE_FETCH,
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
                f"Replace `SELECT *` with explicit column projections on '{evidence.table_name or 'table'}'. "
                "This reduces memory consumption and query execution latency."
            ),
            suggested_code=evidence.remediation_suggestion,
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
