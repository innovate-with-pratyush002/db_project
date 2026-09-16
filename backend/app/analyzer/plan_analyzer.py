"""PostgreSQL Execution Plan Analyzer (EXPLAIN & EXPLAIN ANALYZE Engine).

Executes and parses PostgreSQL execution plans (EXPLAIN FORMAT JSON) against the
target application database. Enforces defensive security rules:
1. Read-only role documentation and transaction-level read-only enforcement.
2. AST classification ensuring EXPLAIN ANALYZE is ONLY executed on read-only SELECT queries
   (never on INSERT/UPDATE/DELETE/mutations to prevent accidental production data modification).
3. Statement timeouts on the target database connection preventing hung queries.
4. An explicit `allow_analyze` config flag (default: False) preventing accidental runtime execution
   in production environments.
5. Structured Pydantic parsing extracting scan types, estimated vs actual rows, joins,
   sort/aggregate operations, planning/execution times, total costs, and buffer statistics.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg
from pydantic import BaseModel, ConfigDict, Field
import sqlglot
from sqlglot import exp

logger = logging.getLogger("app.analyzer.plan_analyzer")


# ==============================================================================
# Security Documentation: Target Database Read-Only Role Recommendation
# ==============================================================================
TARGET_DB_READONLY_ROLE_DOCS = """
RECOMMENDED TARGET DATABASE ROLE CONFIGURATION:
For maximum security, the connection to the application database being analyzed
must use a dedicated read-only role with no write, DDL, or superuser permissions:

    CREATE ROLE db_analyzer_readonly WITH LOGIN PASSWORD '<secure_password>';
    GRANT CONNECT ON DATABASE app_db TO db_analyzer_readonly;
    GRANT USAGE ON SCHEMA public TO db_analyzer_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO db_analyzer_readonly;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO db_analyzer_readonly;
    ALTER ROLE db_analyzer_readonly SET default_transaction_read_only = on;

This ensures that even if an unauthorized statement is attempted, PostgreSQL will
strictly reject any mutation at the database engine level.
"""


# ==============================================================================
# 1. Structured Pydantic Models for Execution Plan Analysis
# ==============================================================================
class ScanNodeInfo(BaseModel):
    """Details of a table or index scan operation in the execution plan."""

    node_type: str = Field(description="Scan type (e.g. Seq Scan, Index Scan, Bitmap Heap Scan)")
    relation_name: str | None = Field(default=None, description="Target table name")
    index_name: str | None = Field(default=None, description="Index utilized if applicable")
    filter: str | None = Field(default=None, description="Filter predicate applied during scan")
    rows_estimated: int = Field(default=0, description="Planner estimated row count")
    rows_actual: int | None = Field(default=None, description="Actual row count if ANALYZE ran")
    total_cost: float = Field(default=0.0, description="Estimated total cost for this scan")

    model_config = ConfigDict(extra="ignore")


class JoinNodeInfo(BaseModel):
    """Details of a relational join operation in the execution plan."""

    join_type: str = Field(description="Join strategy (e.g. Nested Loop, Hash Join, Merge Join)")
    condition: str | None = Field(default=None, description="Join predicate or condition")
    total_cost: float = Field(default=0.0, description="Estimated total cost for this join node")

    model_config = ConfigDict(extra="ignore")


class OperationInfo(BaseModel):
    """Details of sorting, aggregation, or grouping operations."""

    operation_type: str = Field(description="Operation type (e.g. Sort, Aggregate, WindowAgg, Limit)")
    details: str | None = Field(default=None, description="Operation details (e.g. Sort Key, Strategy)")
    total_cost: float = Field(default=0.0, description="Estimated total cost for this operation")

    model_config = ConfigDict(extra="ignore")


class BufferStats(BaseModel):
    """Buffer and cache I/O statistics collected when BUFFERS option is enabled."""

    shared_hit_blocks: int = Field(default=0, description="Blocks read from shared buffer cache")
    shared_read_blocks: int = Field(default=0, description="Blocks read from disk")
    shared_dirtied_blocks: int = Field(default=0, description="Blocks dirtied by query")
    shared_written_blocks: int = Field(default=0, description="Blocks written to disk")
    cache_hit_ratio: float | None = Field(default=None, description="Shared buffer cache hit ratio (0.0 - 1.0)")

    model_config = ConfigDict(extra="ignore")


class ExecutionPlanResult(BaseModel):
    """Structured analysis result of a PostgreSQL execution plan."""

    query: str = Field(description="Original SQL query analyzed")
    is_select: bool = Field(description="True if query is a safe read-only SELECT query")
    analyze_executed: bool = Field(description="True if EXPLAIN ANALYZE was executed, False if plain EXPLAIN")
    planning_time_ms: float | None = Field(default=None, description="Query planning duration in milliseconds")
    execution_time_ms: float | None = Field(default=None, description="Actual execution duration if ANALYZE was run")
    total_cost: float = Field(description="Root node estimated total cost")
    startup_cost: float = Field(description="Root node estimated startup cost")
    estimated_rows: int = Field(description="Planner estimated rows for root node")
    actual_rows: int | None = Field(default=None, description="Actual rows returned if ANALYZE was run")
    estimation_discrepancy_ratio: float | None = Field(
        default=None,
        description="Ratio of actual rows to estimated rows (or vice versa) to detect stale statistics"
    )
    scan_types: list[str] = Field(default_factory=list, description="Unique scan node types found in the plan")
    has_sequential_scan: bool = Field(default=False, description="Flag indicating if any table was sequentially scanned")
    scans: list[ScanNodeInfo] = Field(default_factory=list, description="All scan operations in the plan tree")
    joins: list[JoinNodeInfo] = Field(default_factory=list, description="All join operations in the plan tree")
    sort_operations: list[OperationInfo] = Field(default_factory=list, description="Sort operations in the plan tree")
    aggregate_operations: list[OperationInfo] = Field(default_factory=list, description="Aggregate operations")
    buffers: BufferStats | None = Field(default=None, description="Buffer cache statistics if available")
    raw_plan: dict[str, Any] = Field(default_factory=dict, description="Raw JSON execution plan from PostgreSQL")
    warning_notes: list[str] = Field(default_factory=list, description="Defensive warnings or safety notices")

    model_config = ConfigDict(extra="ignore")


# ==============================================================================
# 2. Defensive SQL Safety Classifier
# ==============================================================================
def is_safe_select_query(sql: str) -> tuple[bool, str]:
    """Verify via AST parsing whether a SQL query is a pure read-only SELECT statement.

    Strict security guarantees:
    - Multiple statements separated by semicolons are strictly rejected.
    - DML statements (INSERT, UPDATE, DELETE, MERGE) are rejected.
    - DDL statements (DROP, CREATE, ALTER, TRUNCATE) are rejected.
    - SELECT ... INTO (creates and populates a new table) is rejected.
    - SELECT ... FOR UPDATE / FOR SHARE (acquires row-level locks) is rejected.
    - Empty queries are rejected.

    Returns:
        (is_safe, reason_or_error_message)
    """
    if not sql or not sql.strip():
        return False, "Empty SQL query"

    try:
        statements = sqlglot.parse(sql.strip(), read="postgres")
    except Exception as exc:
        return False, f"Failed to parse SQL: {exc}"

    if not statements:
        return False, "No valid SQL statements found"

    if len(statements) > 1:
        return False, f"Multiple SQL statements detected ({len(statements)}). Only single statements are permitted."

    stmt = statements[0]

    # Root statement must be a Select or Union of Selects
    if not isinstance(stmt, (exp.Select, exp.Union)):
        return False, f"Non-SELECT statement type '{type(stmt).__name__}' cannot be safely analyzed with EXPLAIN ANALYZE"

    # Reject SELECT ... INTO (table mutation)
    if any(isinstance(node, exp.Into) for node in stmt.walk()):
        return False, "SELECT ... INTO creates a new table and modifies database state"

    # Reject SELECT ... FOR UPDATE / FOR SHARE (row locking)
    if any(isinstance(node, exp.Lock) for node in stmt.walk()) or stmt.args.get("locks"):
        return False, "SELECT with FOR UPDATE/SHARE acquires row locks on the target database"

    return True, "Safe read-only SELECT query"


# ==============================================================================
# 3. Execution Plan Parser
# ==============================================================================
def parse_execution_plan(
    plan_output: str | dict[str, Any] | list[Any],
    query: str,
    is_select: bool,
    analyze_executed: bool,
    warning_notes: list[str] | None = None,
) -> ExecutionPlanResult:
    """Parse a PostgreSQL EXPLAIN (FORMAT JSON) plan dictionary into ExecutionPlanResult.

    Extracts:
    - Root cost, startup cost, estimated rows, actual rows
    - Planning time & execution time
    - Scan nodes (Seq Scan, Index Scan, Index Only Scan, Bitmap Scan, etc.)
    - Join nodes (Nested Loop, Hash Join, Merge Join)
    - Sort and aggregate operations
    - Buffer stats (hits, reads, dirtied, written, hit ratio)
    """
    notes = list(warning_notes) if warning_notes else []

    # Unpack JSON if string
    if isinstance(plan_output, str):
        try:
            plan_data = json.loads(plan_output)
        except Exception as exc:
            raise ValueError(f"Invalid execution plan JSON: {exc}") from exc
    else:
        plan_data = plan_output

    if isinstance(plan_data, list):
        if not plan_data:
            raise ValueError("Empty execution plan list returned by PostgreSQL")
        root_container = plan_data[0]
    elif isinstance(plan_data, dict):
        root_container = plan_data
    else:
        raise ValueError(f"Unexpected execution plan structure: {type(plan_data).__name__}")

    plan_node: dict[str, Any] = root_container.get("Plan", {})
    planning_time = root_container.get("Planning Time")
    execution_time = root_container.get("Execution Time")

    total_cost = float(plan_node.get("Total Cost", 0.0))
    startup_cost = float(plan_node.get("Startup Cost", 0.0))
    estimated_rows = int(plan_node.get("Plan Rows", 0))
    actual_rows = plan_node.get("Actual Rows")
    if actual_rows is not None:
        actual_rows = int(actual_rows)

    # Discrepancy ratio calculation
    discrepancy_ratio: float | None = None
    if actual_rows is not None and estimated_rows > 0:
        discrepancy_ratio = round(actual_rows / estimated_rows, 4)

    scans: list[ScanNodeInfo] = []
    joins: list[JoinNodeInfo] = []
    sorts: list[OperationInfo] = []
    aggregates: list[OperationInfo] = []
    scan_types_set: set[str] = set()

    # Buffer accumulation across the entire plan tree
    total_shared_hit = 0
    total_shared_read = 0
    total_shared_dirtied = 0
    total_shared_written = 0
    has_buffer_info = False

    def walk_nodes(node: dict[str, Any]) -> None:
        nonlocal total_shared_hit, total_shared_read, total_shared_dirtied, total_shared_written, has_buffer_info

        node_type = str(node.get("Node Type", ""))

        # Check buffer info
        if "Shared Hit Blocks" in node or "Shared Read Blocks" in node:
            has_buffer_info = True
            total_shared_hit += int(node.get("Shared Hit Blocks", 0))
            total_shared_read += int(node.get("Shared Read Blocks", 0))
            total_shared_dirtied += int(node.get("Shared Dirtied Blocks", 0))
            total_shared_written += int(node.get("Shared Written Blocks", 0))

        # Scan node detection
        if "Scan" in node_type:
            scan_types_set.add(node_type)
            act_rows = node.get("Actual Rows")
            scans.append(
                ScanNodeInfo(
                    node_type=node_type,
                    relation_name=node.get("Relation Name"),
                    index_name=node.get("Index Name"),
                    filter=node.get("Filter"),
                    rows_estimated=int(node.get("Plan Rows", 0)),
                    rows_actual=int(act_rows) if act_rows is not None else None,
                    total_cost=float(node.get("Total Cost", 0.0)),
                )
            )

        # Join node detection
        if "Join" in node_type or node_type in ("Nested Loop", "Hash Join", "Merge Join"):
            cond = node.get("Hash Cond") or node.get("Join Filter") or node.get("Merge Cond")
            joins.append(
                JoinNodeInfo(
                    join_type=node_type,
                    condition=str(cond) if cond is not None else None,
                    total_cost=float(node.get("Total Cost", 0.0)),
                )
            )

        # Sort node detection
        if "Sort" in node_type:
            sort_key = node.get("Sort Key")
            sorts.append(
                OperationInfo(
                    operation_type=node_type,
                    details=str(sort_key) if sort_key is not None else None,
                    total_cost=float(node.get("Total Cost", 0.0)),
                )
            )

        # Aggregate node detection
        if "Aggregate" in node_type or node_type in ("Aggregate", "Group", "WindowAgg"):
            strategy = node.get("Strategy")
            aggregates.append(
                OperationInfo(
                    operation_type=node_type,
                    details=str(strategy) if strategy is not None else None,
                    total_cost=float(node.get("Total Cost", 0.0)),
                )
            )

        for child in node.get("Plans", []):
            if isinstance(child, dict):
                walk_nodes(child)

    walk_nodes(plan_node)

    # Buffer statistics calculation
    buffers: BufferStats | None = None
    if has_buffer_info:
        cache_hit_ratio: float | None = None
        total_blocks = total_shared_hit + total_shared_read
        if total_blocks > 0:
            cache_hit_ratio = round(total_shared_hit / total_blocks, 4)
        buffers = BufferStats(
            shared_hit_blocks=total_shared_hit,
            shared_read_blocks=total_shared_read,
            shared_dirtied_blocks=total_shared_dirtied,
            shared_written_blocks=total_shared_written,
            cache_hit_ratio=cache_hit_ratio,
        )

    has_seq_scan = "Seq Scan" in scan_types_set

    return ExecutionPlanResult(
        query=query,
        is_select=is_select,
        analyze_executed=analyze_executed,
        planning_time_ms=float(planning_time) if planning_time is not None else None,
        execution_time_ms=float(execution_time) if execution_time is not None else None,
        total_cost=total_cost,
        startup_cost=startup_cost,
        estimated_rows=estimated_rows,
        actual_rows=actual_rows,
        estimation_discrepancy_ratio=discrepancy_ratio,
        scan_types=sorted(list(scan_types_set)),
        has_sequential_scan=has_seq_scan,
        scans=scans,
        joins=joins,
        sort_operations=sorts,
        aggregate_operations=aggregates,
        buffers=buffers,
        raw_plan=root_container,
        warning_notes=notes,
    )


# ==============================================================================
# 4. Target Database Execution Engine
# ==============================================================================
def _build_connection_kwargs(config: str | dict[str, Any]) -> dict[str, Any]:
    """Normalize target connection config (DSN or dictionary) into asyncpg connection kwargs."""
    if isinstance(config, str):
        return {"dsn": config}

    kwargs: dict[str, Any] = {}
    if "dsn" in config:
        kwargs["dsn"] = config["dsn"]
    if "host" in config:
        kwargs["host"] = config["host"]
    if "port" in config:
        kwargs["port"] = int(config["port"])
    if "user" in config:
        kwargs["user"] = config["user"]
    if "password" in config:
        kwargs["password"] = config["password"]
    if "database" in config:
        kwargs["database"] = config["database"]
    elif "dbname" in config:
        kwargs["database"] = config["dbname"]
    if "ssl" in config:
        kwargs["ssl"] = config["ssl"]

    return kwargs


async def explain_query_connection(
    conn: asyncpg.Connection,
    query: str,
    allow_analyze: bool = False,
    timeout_seconds: float = 5.0,
    enforce_read_only: bool = True,
) -> ExecutionPlanResult:
    """Execute EXPLAIN against an active target database asyncpg connection.

    Safety Guarantees:
    - Sets statement_timeout on the connection.
    - If enforce_read_only is True, sets default_transaction_read_only = on.
    - AST checks if the query is a safe SELECT.
    - If query is non-SELECT or allow_analyze is False: executes plain EXPLAIN (FORMAT JSON).
    - If query is safe SELECT AND allow_analyze is True: executes EXPLAIN (FORMAT JSON, ANALYZE, BUFFERS).
    - Executes within an explicit transaction that is always rolled back.
    """
    warning_notes: list[str] = []
    is_select, reason = is_safe_select_query(query)

    # Determine whether ANALYZE can be safely run
    analyze_executed = False
    if not is_select:
        warning_notes.append(
            f"Query was classified as non-SELECT ({reason}). EXPLAIN ANALYZE was downgraded to plain EXPLAIN "
            "to prevent accidental modification of target database records."
        )
    elif not allow_analyze:
        warning_notes.append(
            "allow_analyze is False (default). Running plain EXPLAIN without ANALYZE to protect target database."
        )
    else:
        analyze_executed = True

    # Build the EXPLAIN SQL command
    clean_sql = query.strip().rstrip(";")
    if analyze_executed:
        explain_sql = f"EXPLAIN (FORMAT JSON, ANALYZE, BUFFERS) {clean_sql}"
    else:
        explain_sql = f"EXPLAIN (FORMAT JSON) {clean_sql}"

    safe_timeout_ms = int(max(100, min(60000, int(float(timeout_seconds) * 1000))))

    # Set connection-level statement_timeout and read-only mode
    await conn.execute(f"SET statement_timeout = {safe_timeout_ms};")
    if enforce_read_only:
        await conn.execute("SET default_transaction_read_only = on;")

    # Execute in a transaction with guaranteed ROLLBACK
    tr = conn.transaction(readonly=enforce_read_only)
    await tr.start()
    try:
        raw_result = await conn.fetchval(explain_sql, timeout=timeout_seconds)
    finally:
        # Always rollback the transaction so no artifacts or locks persist
        try:
            await tr.rollback()
        except Exception as rb_exc:
            logger.debug(f"Transaction rollback notice: {rb_exc}")

    if not raw_result:
        raise RuntimeError("Target PostgreSQL database returned an empty execution plan.")

    return parse_execution_plan(
        plan_output=raw_result,
        query=query,
        is_select=is_select,
        analyze_executed=analyze_executed,
        warning_notes=warning_notes,
    )


async def explain_query(
    target_connection_config: str | dict[str, Any],
    query: str,
    allow_analyze: bool = False,
    timeout_seconds: float = 5.0,
    enforce_read_only: bool = True,
) -> ExecutionPlanResult:
    """Connect to target application database, execute EXPLAIN safely, and parse plan.

    Args:
        target_connection_config: DSN string or dictionary with host/port/user/password/database.
        query: Raw SQL query to analyze.
        allow_analyze: Explicit permission flag (default False). Must be True to permit EXPLAIN ANALYZE.
        timeout_seconds: Maximum query duration before statement_timeout triggers (default 5.0s).
        enforce_read_only: Whether to set connection to read-only mode (default True).

    Returns:
        ExecutionPlanResult containing structured plan metrics.
    """
    conn_kwargs = _build_connection_kwargs(target_connection_config)
    conn_kwargs["timeout"] = timeout_seconds

    conn = await asyncpg.connect(**conn_kwargs)
    try:
        return await explain_query_connection(
            conn=conn,
            query=query,
            allow_analyze=allow_analyze,
            timeout_seconds=timeout_seconds,
            enforce_read_only=enforce_read_only,
        )
    finally:
        await conn.close()
