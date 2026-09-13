"""Missing Index Detector (Target Database pg_indexes Metadata Inspection).

Analyzes query execution plans and AST predicates to identify unindexed filter
and join columns on large tables. Adheres to Section 30 design principles:
reports 'possible risk', never claiming 'definitely wrong'.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Sequence

import asyncpg
from sqlalchemy.ext.asyncio import AsyncSession
import sqlglot
from sqlglot import exp

from app.analyzer.plan_analyzer import ExecutionPlanResult
from app.database.models import (
    Finding,
    FindingSeverity,
    FindingType,
    Recommendation,
)

logger = logging.getLogger("app.detectors.index_detector")

DEFAULT_ROW_COUNT_THRESHOLD = 10_000


# ==============================================================================
# 1. Evidence and Finding Models
# ==============================================================================
@dataclass
class MissingIndexEvidence:
    """Structured evidence for a missing index evaluation."""

    table_name: str
    column_name: str
    table_row_count: int
    estimated_rows_scanned: int
    filter_clause: str | None = None
    existing_indexes: list[str] = field(default_factory=list)
    suggested_index_ddl: str = ""
    risk_assessment: str = (
        "Possible performance risk: Filter or join predicate evaluated without a matching index "
        "on a large table, requiring full table inspection."
    )
    severity: FindingSeverity = FindingSeverity.LOW

    def to_details_dict(self) -> dict[str, Any]:
        """Convert evidence into a dictionary for findings.details_json."""
        return {
            "detector": "MISSING_INDEX",
            "table_name": self.table_name,
            "column_name": self.column_name,
            "table_row_count": self.table_row_count,
            "estimated_rows_scanned": self.estimated_rows_scanned,
            "filter_clause": self.filter_clause,
            "existing_indexes": self.existing_indexes,
            "suggested_index_ddl": self.suggested_index_ddl,
            "risk_assessment": self.risk_assessment,
            "severity": self.severity.value,
            "confidence_note": (
                "Possible risk: An index may significantly reduce query latency, "
                "but index creation should be balanced against write amplification and table update frequency."
            ),
        }


# ==============================================================================
# 2. SQL AST Filter Column Extraction
# ==============================================================================
def extract_filter_columns(sql: str) -> list[dict[str, str]]:
    """Extract candidate columns used in WHERE predicates and JOIN ON conditions using AST parsing."""
    if not sql or not sql.strip():
        return []

    try:
        parsed = sqlglot.parse_one(sql.strip(), read="postgres")
    except Exception as exc:
        logger.debug(f"Failed to parse query for index detection: {exc}")
        return []

    if not parsed:
        return []

    # Build table alias mapping (e.g. {'u': 'users', 'o': 'orders'})
    alias_map: dict[str, str] = {}
    tables = list(parsed.find_all(exp.Table))
    for t in tables:
        t_name = t.name
        alias = t.alias or t_name
        alias_map[alias.lower()] = t_name.lower()
        alias_map[t_name.lower()] = t_name.lower()

    single_table_name = tables[0].name.lower() if len(tables) == 1 else None

    results: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    # 1. Extract from WHERE clause
    where_clause = parsed.args.get("where")
    if where_clause:
        for col in where_clause.find_all(exp.Column):
            col_name = col.name.lower()
            col_table = col.table.lower() if col.table else None
            resolved_table = alias_map.get(col_table) if col_table else single_table_name
            if resolved_table and (resolved_table, col_name) not in seen:
                seen.add((resolved_table, col_name))
                results.append(
                    {
                        "table": resolved_table,
                        "column": col_name,
                        "clause": "WHERE",
                    }
                )

    # 2. Extract from JOIN ON clauses
    for join in parsed.find_all(exp.Join):
        for col in join.find_all(exp.Column):
            col_name = col.name.lower()
            col_table = col.table.lower() if col.table else None
            resolved_table = alias_map.get(col_table) if col_table else single_table_name
            if resolved_table and (resolved_table, col_name) not in seen:
                seen.add((resolved_table, col_name))
                results.append(
                    {
                        "table": resolved_table,
                        "column": col_name,
                        "clause": "JOIN",
                    }
                )

    return results


# ==============================================================================
# 3. Metadata Lookup & Index Verification
# ==============================================================================
def is_column_indexed(col_name: str, indexdefs: Sequence[str]) -> bool:
    """Check if a column is covered by any existing index definition."""
    target = col_name.strip().lower()
    for idef in indexdefs:
        # Match parenthesized column expression: USING btree (col1, col2)
        match = re.search(r"\((.+)\)", idef)
        if match:
            cols_str = match.group(1).lower()
            cols = [c.strip().strip('"').strip("'") for c in cols_str.split(",")]
            for c in cols:
                # Direct match or functional expression like lower(email)
                if c == target or re.search(r"\b" + re.escape(target) + r"\b", c):
                    return True
    return False


async def query_target_table_metadata(
    conn: asyncpg.Connection,
    table_name: str,
) -> dict[str, Any]:
    """Query target PostgreSQL database for table row count estimate and pg_indexes definitions."""
    # 1. Approximate row count from pg_class
    row_count_sql = """
        SELECT COALESCE(reltuples::bigint, 0) AS estimated_rows
        FROM pg_class
        JOIN pg_namespace ON pg_namespace.oid = pg_class.relnamespace
        WHERE relname = $1 AND pg_namespace.nspname NOT IN ('pg_catalog', 'information_schema')
        LIMIT 1;
    """
    row_count = await conn.fetchval(row_count_sql, table_name)
    if row_count is None or row_count < 0:
        row_count = 0

    # 2. Existing index definitions from pg_indexes
    index_sql = """
        SELECT indexname, indexdef
        FROM pg_indexes
        WHERE tablename = $1 AND schemaname NOT IN ('pg_catalog', 'information_schema');
    """
    rows = await conn.fetch(index_sql, table_name)
    indexes = [dict(r) for r in rows]

    return {
        "row_count": int(row_count),
        "indexes": indexes,
    }


def calculate_missing_index_severity(row_count: int) -> FindingSeverity:
    """Calculate severity based on table row count."""
    if row_count >= 1_000_000:
        return FindingSeverity.HIGH
    elif row_count >= 100_000:
        return FindingSeverity.HIGH
    elif row_count >= 10_000:
        return FindingSeverity.MEDIUM
    return FindingSeverity.LOW


# ==============================================================================
# 4. Detector Core Logic
# ==============================================================================
async def detect_missing_indexes(
    plan_result: ExecutionPlanResult,
    target_conn: asyncpg.Connection | None = None,
    table_metadata: dict[str, dict[str, Any]] | None = None,
    row_count_threshold: int = DEFAULT_ROW_COUNT_THRESHOLD,
) -> list[MissingIndexEvidence]:
    """Analyze query execution plan and table indexes, flagging unindexed columns on large tables.

    Args:
        plan_result: ExecutionPlanResult from Step 8.
        target_conn: Optional asyncpg connection to query live pg_indexes.
        table_metadata: Optional pre-loaded or mock metadata mapping table_name -> {row_count, indexes}.
        row_count_threshold: Minimum table rows before an unindexed column is flagged (default 10,000).

    Returns:
        List of MissingIndexEvidence objects reporting possible performance risks.
    """
    filter_cols = extract_filter_columns(plan_result.query)
    if not filter_cols:
        return []

    # Build table -> scanned rows mapping from plan scans
    table_scanned_rows: dict[str, int] = {}
    for scan in plan_result.scans:
        if scan.relation_name:
            rel = scan.relation_name.lower()
            table_scanned_rows[rel] = max(
                table_scanned_rows.get(rel, 0),
                scan.rows_estimated,
                scan.rows_actual or 0,
            )

    findings: list[MissingIndexEvidence] = []
    metadata_cache: dict[str, dict[str, Any]] = dict(table_metadata or {})

    for item in filter_cols:
        table_name = item["table"]
        column_name = item["column"]
        clause = item["clause"]

        # Fetch metadata if not in cache
        if table_name not in metadata_cache and target_conn:
            try:
                metadata_cache[table_name] = await query_target_table_metadata(target_conn, table_name)
            except Exception as exc:
                logger.debug(f"Error querying target metadata for table '{table_name}': {exc}")
                continue

        meta = metadata_cache.get(table_name)
        if not meta:
            # Fall back to rows estimated from execution plan if metadata unavailable
            estimated_rows = table_scanned_rows.get(table_name, 0)
            meta = {"row_count": estimated_rows, "indexes": []}

        table_rows = int(meta.get("row_count", 0))
        # Use maximum of catalog row count or execution plan scanned rows
        effective_row_count = max(table_rows, table_scanned_rows.get(table_name, 0))

        # Check threshold
        if effective_row_count < row_count_threshold:
            continue

        raw_indexes = meta.get("indexes", [])
        index_defs: list[str] = [
            idx.get("indexdef", "") if isinstance(idx, dict) else str(idx)
            for idx in raw_indexes
        ]
        index_names: list[str] = [
            idx.get("indexname", "") if isinstance(idx, dict) else f"index_{i}"
            for i, idx in enumerate(raw_indexes)
        ]

        # Check if column is indexed
        if not is_column_indexed(column_name, index_defs):
            severity = calculate_missing_index_severity(effective_row_count)
            suggested_ddl = f"CREATE INDEX CONCURRENTLY idx_{table_name}_{column_name} ON {table_name} ({column_name});"
            scanned_est = table_scanned_rows.get(table_name, effective_row_count)

            findings.append(
                MissingIndexEvidence(
                    table_name=table_name,
                    column_name=column_name,
                    table_row_count=effective_row_count,
                    estimated_rows_scanned=scanned_est,
                    filter_clause=f"{clause} predicate on {column_name}",
                    existing_indexes=index_names,
                    suggested_index_ddl=suggested_ddl,
                    risk_assessment=(
                        f"Possible performance risk: Column '{column_name}' on table '{table_name}' "
                        f"({effective_row_count:,} rows) is filtered in a {clause} clause without an index. "
                        "PostgreSQL must evaluate every record sequentially."
                    ),
                    severity=severity,
                )
            )

    return findings


# ==============================================================================
# 5. Database Persistence Service
# ==============================================================================
async def detect_and_persist_missing_indexes(
    db: AsyncSession,
    analysis_run_id: str,
    plan_result: ExecutionPlanResult,
    target_conn: asyncpg.Connection | None = None,
    table_metadata: dict[str, dict[str, Any]] | None = None,
    row_count_threshold: int = DEFAULT_ROW_COUNT_THRESHOLD,
    auto_commit: bool = True,
) -> list[Finding]:
    """Detect unindexed columns on large tables and persist Finding & Recommendation records."""
    evidence_list = await detect_missing_indexes(
        plan_result=plan_result,
        target_conn=target_conn,
        table_metadata=table_metadata,
        row_count_threshold=row_count_threshold,
    )

    created_findings: list[Finding] = []
    for evidence in evidence_list:
        finding = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            type=FindingType.MISSING_INDEX,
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
                f"Evaluate creating a B-Tree index on '{evidence.table_name}.{evidence.column_name}'. "
                f"This can convert a {evidence.estimated_rows_scanned:,} row table scan into an Index Scan."
            ),
            suggested_code=evidence.suggested_index_ddl,
        )
        db.add(recommendation)
        created_findings.append(finding)

    if auto_commit:
        await db.commit()

    return created_findings
