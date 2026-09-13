"""Deterministic performance and risk rule detectors."""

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
]

