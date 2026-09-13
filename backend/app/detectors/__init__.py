"""Deterministic performance and risk rule detectors."""

from app.detectors.expensive_join import (
    DEFAULT_COST_THRESHOLD,
    DEFAULT_LARGE_ROWS_THRESHOLD,
    DEFAULT_MULTIPLE_JOINS_THRESHOLD,
    ExpensiveJoinEvidence,
    calculate_expensive_join_severity,
    detect_and_persist_expensive_joins,
    detect_expensive_joins,
)
from app.detectors.excessive_fetch import (
    DEFAULT_COLUMN_COUNT_THRESHOLD,
    DEFAULT_EXCESSIVE_ROWS_THRESHOLD,
    ExcessiveFetchEvidence,
    calculate_excessive_fetch_severity,
    detect_and_persist_excessive_fetch,
    detect_excessive_fetch,
    inspect_query_fetch,
)
from app.detectors.index_detector import (
    DEFAULT_ROW_COUNT_THRESHOLD,
    MissingIndexEvidence,
    calculate_missing_index_severity,
    detect_and_persist_missing_indexes,
    detect_missing_indexes,
    extract_filter_columns,
    is_column_indexed,
)
from app.detectors.n_plus_one import (
    SCALABILITY_DISCLAIMER,
    NPlusOnePatternResult,
    ScalabilityProjection,
    calculate_n_plus_one_severity,
    compute_scalability_projections,
    detect_and_persist_n_plus_one,
    detect_n_plus_one_patterns,
)
from app.detectors.repeated_query import (
    DEFAULT_REPEAT_THRESHOLD,
    DEFAULT_WINDOW_SECONDS,
    RepeatedQueryEvidence,
    calculate_repeated_query_severity,
    detect_and_persist_repeated_queries,
    detect_repeated_queries,
)
from app.detectors.sequential_scan import (
    DEFAULT_SELECTIVE_THRESHOLD,
    DEFAULT_SMALL_TABLE_THRESHOLD,
    SequentialScanEvidence,
    calculate_seq_scan_severity,
    detect_and_persist_sequential_scans,
    detect_sequential_scans,
)

__all__ = [
    "detect_n_plus_one_patterns",
    "detect_and_persist_n_plus_one",
    "calculate_n_plus_one_severity",
    "compute_scalability_projections",
    "NPlusOnePatternResult",
    "ScalabilityProjection",
    "SCALABILITY_DISCLAIMER",
    "detect_missing_indexes",
    "detect_and_persist_missing_indexes",
    "calculate_missing_index_severity",
    "extract_filter_columns",
    "is_column_indexed",
    "MissingIndexEvidence",
    "DEFAULT_ROW_COUNT_THRESHOLD",
    "detect_sequential_scans",
    "detect_and_persist_sequential_scans",
    "calculate_seq_scan_severity",
    "SequentialScanEvidence",
    "DEFAULT_SMALL_TABLE_THRESHOLD",
    "DEFAULT_SELECTIVE_THRESHOLD",
    "detect_expensive_joins",
    "detect_and_persist_expensive_joins",
    "calculate_expensive_join_severity",
    "ExpensiveJoinEvidence",
    "DEFAULT_COST_THRESHOLD",
    "DEFAULT_LARGE_ROWS_THRESHOLD",
    "DEFAULT_MULTIPLE_JOINS_THRESHOLD",
    "detect_repeated_queries",
    "detect_and_persist_repeated_queries",
    "calculate_repeated_query_severity",
    "RepeatedQueryEvidence",
    "DEFAULT_REPEAT_THRESHOLD",
    "DEFAULT_WINDOW_SECONDS",
    "detect_excessive_fetch",
    "detect_and_persist_excessive_fetch",
    "calculate_excessive_fetch_severity",
    "ExcessiveFetchEvidence",
    "inspect_query_fetch",
    "DEFAULT_COLUMN_COUNT_THRESHOLD",
    "DEFAULT_EXCESSIVE_ROWS_THRESHOLD",
]


