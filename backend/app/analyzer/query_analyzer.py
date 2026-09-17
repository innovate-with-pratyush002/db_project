"""SQL Query Analyzer & Normalization Engine.

Provides AST-based query normalization (sqlglot + sqlparse fallback),
pattern clustering, execution metric aggregation, database persistence into
internal analyzer tables (`queries`, `query_executions`), and an async service
for processing query batches within the context of an analysis run.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Sequence

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
import sqlparse
from sqlparse import tokens as T
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AnalysisRun, Query, QueryExecution

logger = logging.getLogger("app.analyzer.query_analyzer")


# ==============================================================================
# Helper Functions
# ==============================================================================
def to_utc_datetime(val: Any) -> datetime:
    """Convert a timestamp (epoch float/int, ISO string, datetime, or None) to UTC datetime."""
    if val is None:
        return datetime.now(timezone.utc)
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc)
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(val, tz=timezone.utc)
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


# ==============================================================================
# 1. AST-Based SQL Query Normalization
# ==============================================================================
def _fallback_normalize_sqlparse(sql: str) -> str:
    """Fallback query normalizer using sqlparse token stream when AST parsing fails.

    Replaces literal token values (integers, floats, strings, hex) with '?' placeholders
    and strips comments. Strictly uses parser tokens, never regex.
    """
    try:
        formatted = sqlparse.format(sql, strip_comments=True).strip()
        parsed = sqlparse.parse(formatted)
        if not parsed:
            return " ".join(sql.split())

        statements_out: list[str] = []
        for stmt in parsed:
            tokens_out: list[str] = []
            for token in stmt.flatten():
                if token.ttype in T.Literal:
                    tokens_out.append("?")
                else:
                    tokens_out.append(token.value)
            statements_out.append(" ".join("".join(tokens_out).split()))
        return "; ".join(statements_out)
    except Exception as exc:
        logger.debug(f"sqlparse fallback error: {exc}")
        return " ".join(sql.split())


def normalize_query(
    sql: str,
    dialect: str = "postgres",
    collapse_in_lists: bool = True,
) -> str:
    """Normalize raw SQL query into a canonical parameterized query pattern using AST parsing.

    Converts literal values (integers, floats, strings, booleans), bind parameters
    ($1, :param, %s), and optionally literal IN lists into uniform '?' placeholders.
    Comments are stripped and SQL formatting is standardized.

    Strictly uses AST parser libraries (sqlglot with sqlparse fallback);
    does NOT use regex since regex fails on SQL edge cases.

    Example:
        'SELECT * FROM users WHERE id = 1' -> 'SELECT * FROM users WHERE id = ?'
        'SELECT * FROM users WHERE id = 2' -> 'SELECT * FROM users WHERE id = ?'
    """
    if not sql or not sql.strip():
        return ""

    try:
        parsed = sqlglot.parse_one(sql.strip(), read=dialect)
        if parsed is None:
            return _fallback_normalize_sqlparse(sql)

        # Strip all inline and block comments from AST
        for node in parsed.walk():
            node.comments = None

        def transformer(node: exp.Expression) -> exp.Expression:
            # Optionally collapse literal IN lists: WHERE id IN (1, 2, 3) -> WHERE id IN (?)
            if collapse_in_lists and isinstance(node, exp.In):
                if node.expressions:
                    new_in = node.copy()
                    new_in.set("expressions", [exp.var("?")])
                    return new_in

            # Replace literal expressions (strings, numbers, hex, bitstrings)
            if isinstance(node, exp.Literal):
                return exp.var("?")

            # Replace boolean literals (TRUE, FALSE)
            if isinstance(node, exp.Boolean):
                return exp.var("?")

            # Replace parameters and placeholders ($1, :id, ?, %s)
            if isinstance(node, (exp.Parameter, exp.Placeholder)):
                return exp.var("?")

            return node

        transformed = parsed.transform(transformer)
        normalized = transformed.sql(dialect=dialect).strip("; ")
        return " ".join(normalized.split())

    except (ParseError, TokenError, Exception) as exc:
        logger.debug(f"sqlglot AST parse exception for query '{sql[:50]}...': {exc}. Using sqlparse fallback.")
        return _fallback_normalize_sqlparse(sql)


# ==============================================================================
# 2. Query Telemetry Data Structures & Grouping
# ==============================================================================
@dataclass
class QueryExecutionItem:
    """Single captured query execution instance."""

    raw_sql: str
    execution_time_ms: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    call_location_file: str | None = None
    call_location_line: int | None = None
    transaction_id: str | None = None
    parameters: Any = None

    @classmethod
    def from_item(cls, item: Any) -> QueryExecutionItem:
        """Coerce dict, Pydantic model, or raw string into QueryExecutionItem."""
        if isinstance(item, str):
            return cls(
                raw_sql=item,
                execution_time_ms=0.0,
                timestamp=datetime.now(timezone.utc),
            )
        if isinstance(item, dict):
            raw_sql = str(item.get("raw_sql") or item.get("query") or "")
            exec_time = float(item.get("execution_time_ms") or item.get("duration_ms") or 0.0)
            return cls(
                raw_sql=raw_sql,
                execution_time_ms=exec_time,
                timestamp=to_utc_datetime(item.get("timestamp")),
                call_location_file=item.get("call_location_file"),
                call_location_line=item.get("call_location_line"),
                transaction_id=item.get("transaction_id"),
                parameters=item.get("parameters"),
            )
        if hasattr(item, "raw_sql"):
            raw_sql = str(item.raw_sql)
            exec_time = float(getattr(item, "execution_time_ms", 0.0))
            return cls(
                raw_sql=raw_sql,
                execution_time_ms=exec_time,
                timestamp=to_utc_datetime(getattr(item, "timestamp", None)),
                call_location_file=getattr(item, "call_location_file", None),
                call_location_line=getattr(item, "call_location_line", None),
                transaction_id=getattr(item, "transaction_id", None),
                parameters=getattr(item, "parameters", None),
            )
        return cls(raw_sql=str(item), execution_time_ms=0.0)


@dataclass
class QueryGroupStats:
    """Group of executions sharing the same normalized SQL pattern."""

    normalized_pattern: str
    raw_example: str
    execution_count: int
    total_execution_time_ms: float
    avg_execution_time_ms: float
    min_execution_time_ms: float
    max_execution_time_ms: float
    first_seen: datetime
    last_seen: datetime
    executions: list[QueryExecutionItem] = field(default_factory=list)


def group_queries(
    queries: Sequence[QueryExecutionItem | dict[str, Any] | Any],
    dialect: str = "postgres",
    collapse_in_lists: bool = True,
) -> dict[str, QueryGroupStats]:
    """Group captured queries by their normalized pattern and compute execution metrics.

    For each group:
      - execution count
      - avg/min/max/total execution time in milliseconds
      - first_seen/last_seen timestamps (UTC)
      - representative raw SQL example

    Returns a mapping of normalized_pattern -> QueryGroupStats.
    """
    groups: dict[str, list[QueryExecutionItem]] = {}
    raw_examples: dict[str, str] = {}

    for raw_item in queries:
        exec_item = QueryExecutionItem.from_item(raw_item)
        if not exec_item.raw_sql.strip():
            continue

        pattern = normalize_query(
            exec_item.raw_sql,
            dialect=dialect,
            collapse_in_lists=collapse_in_lists,
        )
        if not pattern:
            continue

        if pattern not in groups:
            groups[pattern] = []
            raw_examples[pattern] = exec_item.raw_sql

        groups[pattern].append(exec_item)

    results: dict[str, QueryGroupStats] = {}
    for pattern, items in groups.items():
        count = len(items)
        durations = [item.execution_time_ms for item in items]
        total_time = sum(durations)
        avg_time = total_time / count if count > 0 else 0.0
        min_time = min(durations) if durations else 0.0
        max_time = max(durations) if durations else 0.0

        timestamps = [item.timestamp for item in items]
        first_seen = min(timestamps) if timestamps else datetime.now(timezone.utc)
        last_seen = max(timestamps) if timestamps else datetime.now(timezone.utc)

        results[pattern] = QueryGroupStats(
            normalized_pattern=pattern,
            raw_example=raw_examples[pattern],
            execution_count=count,
            total_execution_time_ms=round(total_time, 4),
            avg_execution_time_ms=round(avg_time, 4),
            min_execution_time_ms=round(min_time, 4),
            max_execution_time_ms=round(max_time, 4),
            first_seen=first_seen,
            last_seen=last_seen,
            executions=items,
        )

    return results


# ==============================================================================
# 3. Summary Return Models
# ==============================================================================
@dataclass
class QueryPatternSummary:
    """Summary of a persisted query pattern and its execution metrics."""

    query_id: str
    normalized_pattern: str
    raw_example: str
    execution_count: int
    total_execution_time_ms: float
    avg_execution_time_ms: float
    min_execution_time_ms: float
    max_execution_time_ms: float
    first_seen: datetime
    last_seen: datetime


@dataclass
class QueryAnalysisSummary:
    """Summary result returned by analyze_queries for an analysis run."""

    analysis_run_id: str
    project_id: str
    total_queries_analyzed: int
    unique_patterns_count: int
    total_execution_time_ms: float
    avg_execution_time_ms: float
    min_execution_time_ms: float
    max_execution_time_ms: float
    slowest_pattern: str | None
    most_frequent_pattern: str | None
    pattern_groups: list[QueryPatternSummary] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert summary into a JSON-serializable dictionary."""
        return {
            "analysis_run_id": self.analysis_run_id,
            "project_id": self.project_id,
            "total_queries_analyzed": self.total_queries_analyzed,
            "unique_patterns_count": self.unique_patterns_count,
            "total_execution_time_ms": round(self.total_execution_time_ms, 3),
            "avg_execution_time_ms": round(self.avg_execution_time_ms, 3),
            "min_execution_time_ms": round(self.min_execution_time_ms, 3),
            "max_execution_time_ms": round(self.max_execution_time_ms, 3),
            "slowest_pattern": self.slowest_pattern,
            "most_frequent_pattern": self.most_frequent_pattern,
            "pattern_groups": [
                {
                    "query_id": p.query_id,
                    "normalized_pattern": p.normalized_pattern,
                    "raw_example": p.raw_example,
                    "execution_count": p.execution_count,
                    "total_execution_time_ms": round(p.total_execution_time_ms, 3),
                    "avg_execution_time_ms": round(p.avg_execution_time_ms, 3),
                    "min_execution_time_ms": round(p.min_execution_time_ms, 3),
                    "max_execution_time_ms": round(p.max_execution_time_ms, 3),
                    "first_seen": p.first_seen.isoformat(),
                    "last_seen": p.last_seen.isoformat(),
                }
                for p in self.pattern_groups
            ],
        }


# ==============================================================================
# 4. Async Service Function: Persist Captured Telemetry
# ==============================================================================
async def persist_query_telemetry(
    db: AsyncSession,
    project_id: str,
    captured_queries: Sequence[QueryExecutionItem | dict[str, Any] | Any],
    analysis_run_id: str | None = None,
    dialect: str = "postgres",
    collapse_in_lists: bool = True,
    auto_commit: bool = True,
) -> list[QueryExecution]:
    """Persist a batch of captured queries into `queries` and `query_executions`.

    Groups queries by their AST-normalized patterns, deduplicates against existing
    records in the project's `queries` catalog (updating first_seen, last_seen, and
    raw_example), and inserts a corresponding `QueryExecution` for each execution.

    If `analysis_run_id` is None, executions are stored unassigned for pickup
    by future analysis runs.
    """
    grouped = group_queries(
        captured_queries,
        dialect=dialect,
        collapse_in_lists=collapse_in_lists,
    )
    if not grouped:
        return []

    persisted_executions: list[QueryExecution] = []

    for pattern, group in grouped.items():
        stmt = select(Query).where(
            Query.project_id == project_id,
            Query.normalized_pattern == pattern,
        )
        result = await db.execute(stmt)
        query_record = result.scalars().first()

        if query_record is None:
            query_record = Query(
                id=str(uuid.uuid4()),
                project_id=project_id,
                normalized_pattern=pattern,
                raw_example=group.raw_example,
                first_seen=group.first_seen,
                last_seen=group.last_seen,
            )
            db.add(query_record)
            await db.flush()  # Populate query_record.id
        else:
            current_first = to_utc_datetime(query_record.first_seen)
            current_last = to_utc_datetime(query_record.last_seen)

            if group.first_seen < current_first:
                query_record.first_seen = group.first_seen
            if group.last_seen > current_last:
                query_record.last_seen = group.last_seen
            if not query_record.raw_example:
                query_record.raw_example = group.raw_example

        for exec_item in group.executions:
            execution_record = QueryExecution(
                id=str(uuid.uuid4()),
                query_id=query_record.id,
                analysis_run_id=analysis_run_id,
                execution_time_ms=exec_item.execution_time_ms,
                timestamp=exec_item.timestamp,
                call_location_file=exec_item.call_location_file,
                call_location_line=exec_item.call_location_line,
                transaction_id=exec_item.transaction_id,
            )
            db.add(execution_record)
            persisted_executions.append(execution_record)

    if auto_commit:
        await db.commit()

    return persisted_executions


persist_queries = persist_query_telemetry


# ==============================================================================
# 5. Async Service Function: Process & Persist Queries for Analysis Run
# ==============================================================================
async def analyze_queries(
    db: AsyncSession,
    project_id: str,
    analysis_run_id: str,
    captured_queries: Sequence[QueryExecutionItem | dict[str, Any] | Any],
    dialect: str = "postgres",
    collapse_in_lists: bool = True,
    auto_commit: bool = True,
) -> QueryAnalysisSummary:
    """Async service function that processes captured query telemetry within an analysis_run.

    1. Validates that the specified analysis_run exists and belongs to project_id.
    2. Groups queries by their AST-normalized patterns and calculates metrics.
    3. Finds or inserts records in the `queries` catalog table.
    4. Persists individual execution instances into `query_executions`.
    5. Updates the `analysis_runs.total_queries_analyzed` counter.
    6. Returns a QueryAnalysisSummary detailing execution statistics.
    """
    # 1. Validate AnalysisRun
    run = await db.get(AnalysisRun, analysis_run_id)
    if not run:
        raise ValueError(f"AnalysisRun '{analysis_run_id}' not found")
    if run.project_id != project_id:
        raise ValueError(
            f"AnalysisRun '{analysis_run_id}' belongs to project '{run.project_id}', "
            f"not '{project_id}'"
        )

    # 2. Group queries
    grouped = group_queries(
        captured_queries,
        dialect=dialect,
        collapse_in_lists=collapse_in_lists,
    )

    if not grouped:
        return QueryAnalysisSummary(
            analysis_run_id=analysis_run_id,
            project_id=project_id,
            total_queries_analyzed=0,
            unique_patterns_count=0,
            total_execution_time_ms=0.0,
            avg_execution_time_ms=0.0,
            min_execution_time_ms=0.0,
            max_execution_time_ms=0.0,
            slowest_pattern=None,
            most_frequent_pattern=None,
            pattern_groups=[],
        )

    pattern_summaries: list[QueryPatternSummary] = []
    total_executions_count = 0
    total_execution_time_ms = 0.0
    slowest_pattern: str | None = None
    highest_avg_time = -1.0
    most_frequent_pattern: str | None = None
    highest_count = -1

    all_min_times: list[float] = []
    all_max_times: list[float] = []

    # 3. Persist queries and query_executions
    for pattern, group in grouped.items():
        # Look up existing Query for this project and pattern
        stmt = select(Query).where(
            Query.project_id == project_id,
            Query.normalized_pattern == pattern,
        )
        result = await db.execute(stmt)
        query_record = result.scalars().first()

        if query_record is None:
            query_record = Query(
                id=str(uuid.uuid4()),
                project_id=project_id,
                normalized_pattern=pattern,
                raw_example=group.raw_example,
                first_seen=group.first_seen,
                last_seen=group.last_seen,
            )
            db.add(query_record)
            await db.flush()  # Populate query_record.id
        else:
            # Update timestamps safely handling naive datetimes (e.g. from SQLite in tests)
            current_first = to_utc_datetime(query_record.first_seen)
            current_last = to_utc_datetime(query_record.last_seen)

            if group.first_seen < current_first:
                query_record.first_seen = group.first_seen
            if group.last_seen > current_last:
                query_record.last_seen = group.last_seen
            if not query_record.raw_example:
                query_record.raw_example = group.raw_example


        # Persist individual QueryExecution records
        for exec_item in group.executions:
            execution_record = QueryExecution(
                id=str(uuid.uuid4()),
                query_id=query_record.id,
                analysis_run_id=analysis_run_id,
                execution_time_ms=exec_item.execution_time_ms,
                timestamp=exec_item.timestamp,
                call_location_file=exec_item.call_location_file,
                call_location_line=exec_item.call_location_line,
                transaction_id=exec_item.transaction_id,
            )
            db.add(execution_record)

        # Track global statistics
        total_executions_count += group.execution_count
        total_execution_time_ms += group.total_execution_time_ms
        all_min_times.append(group.min_execution_time_ms)
        all_max_times.append(group.max_execution_time_ms)

        if group.avg_execution_time_ms > highest_avg_time:
            highest_avg_time = group.avg_execution_time_ms
            slowest_pattern = pattern

        if group.execution_count > highest_count:
            highest_count = group.execution_count
            most_frequent_pattern = pattern

        pattern_summaries.append(
            QueryPatternSummary(
                query_id=query_record.id,
                normalized_pattern=pattern,
                raw_example=group.raw_example,
                execution_count=group.execution_count,
                total_execution_time_ms=group.total_execution_time_ms,
                avg_execution_time_ms=group.avg_execution_time_ms,
                min_execution_time_ms=group.min_execution_time_ms,
                max_execution_time_ms=group.max_execution_time_ms,
                first_seen=group.first_seen,
                last_seen=group.last_seen,
            )
        )

    # 4. Update AnalysisRun
    run.total_queries_analyzed += total_executions_count

    if auto_commit:
        await db.commit()

    overall_avg = (
        total_execution_time_ms / total_executions_count
        if total_executions_count > 0
        else 0.0
    )
    overall_min = min(all_min_times) if all_min_times else 0.0
    overall_max = max(all_max_times) if all_max_times else 0.0

    return QueryAnalysisSummary(
        analysis_run_id=analysis_run_id,
        project_id=project_id,
        total_queries_analyzed=total_executions_count,
        unique_patterns_count=len(grouped),
        total_execution_time_ms=round(total_execution_time_ms, 4),
        avg_execution_time_ms=round(overall_avg, 4),
        min_execution_time_ms=round(overall_min, 4),
        max_execution_time_ms=round(overall_max, 4),
        slowest_pattern=slowest_pattern,
        most_frequent_pattern=most_frequent_pattern,
        pattern_groups=pattern_summaries,
    )


# Convenience alias
analyze_queries_and_persist = analyze_queries
