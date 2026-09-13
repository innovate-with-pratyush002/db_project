"""Deterministic performance and risk rule detectors."""

from app.detectors.n_plus_one import (
    SCALABILITY_DISCLAIMER,
    NPlusOnePatternResult,
    ScalabilityProjection,
    calculate_n_plus_one_severity,
    compute_scalability_projections,
    detect_and_persist_n_plus_one,
    detect_n_plus_one_patterns,
)

__all__ = [
    "detect_n_plus_one_patterns",
    "detect_and_persist_n_plus_one",
    "calculate_n_plus_one_severity",
    "compute_scalability_projections",
    "NPlusOnePatternResult",
    "ScalabilityProjection",
    "SCALABILITY_DISCLAIMER",
]
