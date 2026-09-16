"""Tests for Scalability Risk Analyzer (backend/app/analyzer/scalability.py)."""

import pytest

from app.analyzer.plan_analyzer import ExecutionPlanResult, ScanNodeInfo
from app.analyzer.scalability import (
    MeasuredPerformance,
    ProjectedScalabilityRisk,
    ScalabilityAnalysisResult,
    ScalabilityRiskLevel,
    compute_asymptotic_projections,
    evaluate_scalability,
)


class TestScalabilityAnalyzer:
    """Test evaluate_scalability scoring matrix and output formatting."""

    def test_seq_scan_on_small_table_is_low_risk(self):
        """Verify sequential scan on small tables (<1,000 rows) is classified as LOW risk per doc section 2.4/15."""
        result = evaluate_scalability(
            table_cardinality=450,
            scan_type="Seq Scan",
            estimated_cost=15.0,
            query_frequency=2.0,
            index_present=False,
            selectivity=0.02,
            current_execution_time_ms=0.85,
            table_name="config_items",
        )

        assert isinstance(result, ScalabilityAnalysisResult)
        assert result.projected_scalability_risk.risk_level == ScalabilityRiskLevel.LOW
        assert result.projected_scalability_risk.risk_score <= 30
        assert "small-table threshold" in result.projected_scalability_risk.risk_factors[0]

        # Verify two separate fields
        assert result.current_measured_performance.table_cardinality == 450
        assert result.current_measured_performance.execution_time_ms == 0.85
        assert result.projected_scalability_risk.complexity_class == "O(N)"

    def test_seq_scan_large_table_unindexed_selective_is_high_risk(self):
        """Verify sequential scan on large table without index for selective query triggers HIGH risk."""
        result = evaluate_scalability(
            table_cardinality=150_000,
            scan_type="Seq Scan",
            estimated_cost=4500.0,
            query_frequency=15.0,  # High frequency
            index_present=False,
            selectivity=0.001,  # Highly selective point lookup
            current_execution_time_ms=85.0,
            table_name="orders",
        )

        assert result.projected_scalability_risk.risk_level == ScalabilityRiskLevel.HIGH
        assert result.projected_scalability_risk.risk_score >= 85
        assert result.projected_scalability_risk.complexity_class == "O(N)"
        assert len(result.recommendations) > 0
        assert "Create an index" in result.recommendations[0]

    def test_seq_scan_large_table_non_selective_is_medium_risk(self):
        """Verify sequential scan on large table for bulk/non-selective query triggers MEDIUM risk."""
        result = evaluate_scalability(
            table_cardinality=100_000,
            scan_type="Seq Scan",
            estimated_cost=3200.0,
            query_frequency=1.0,
            index_present=False,
            selectivity=0.40,  # 40% of rows returned (bulk report)
            table_name="analytics_events",
        )

        assert result.projected_scalability_risk.risk_level == ScalabilityRiskLevel.MEDIUM
        assert 50 <= result.projected_scalability_risk.risk_score <= 70

    def test_index_scan_on_large_table_is_low_risk(self):
        """Verify index scan on large table is classified as LOW risk with O(log N) complexity."""
        result = evaluate_scalability(
            table_cardinality=500_000,
            scan_type="Index Scan",
            estimated_cost=8.45,
            query_frequency=25.0,
            index_present=True,
            selectivity=0.0001,
            current_execution_time_ms=1.2,
            table_name="users",
        )

        assert result.projected_scalability_risk.risk_level == ScalabilityRiskLevel.LOW
        assert result.projected_scalability_risk.complexity_class == "O(log N)"
        assert result.projected_scalability_risk.risk_score <= 30

    def test_medium_table_frequency_sensitivity(self):
        """Verify query frequency influences risk level on medium-sized tables (1K - 50K rows)."""
        # Low frequency -> MEDIUM
        res_low_freq = evaluate_scalability(
            table_cardinality=25_000,
            scan_type="Seq Scan",
            estimated_cost=650.0,
            query_frequency=1.0,
            index_present=False,
            selectivity=0.01,
            table_name="transactions",
        )
        assert res_low_freq.projected_scalability_risk.risk_level == ScalabilityRiskLevel.MEDIUM

        # High frequency -> HIGH
        res_high_freq = evaluate_scalability(
            table_cardinality=25_000,
            scan_type="Seq Scan",
            estimated_cost=650.0,
            query_frequency=25.0,
            index_present=False,
            selectivity=0.01,
            table_name="transactions",
        )
        assert res_high_freq.projected_scalability_risk.risk_level == ScalabilityRiskLevel.HIGH

    def test_separate_measured_and_projected_fields(self):
        """CRITICAL REQUIREMENT (Doc Section 15): Assert measured performance and projected risk are separate fields."""
        result = evaluate_scalability(
            table_cardinality=75_000,
            scan_type="Seq Scan",
            estimated_cost=1850.0,
            query_frequency=5.0,
            index_present=False,
            selectivity=0.02,
            current_execution_time_ms=42.5,
            table_name="invoices",
        )

        # Field 1: current_measured_performance
        measured = result.current_measured_performance
        assert isinstance(measured, MeasuredPerformance)
        assert measured.execution_time_ms == 42.5
        assert measured.estimated_cost == 1850.0
        assert measured.scan_type == "Seq Scan"
        assert measured.table_cardinality == 75_000
        assert "Currently executing with Seq Scan on 75,000 rows" in measured.summary

        # Field 2: projected_scalability_risk
        projected = result.projected_scalability_risk
        assert isinstance(projected, ProjectedScalabilityRisk)
        assert projected.risk_level == ScalabilityRiskLevel.HIGH
        assert len(projected.projections_at_scale) == 2
        # Check scale multipliers (10x and 100x)
        assert projected.projections_at_scale[0]["scale_factor"] == "10x"
        assert projected.projections_at_scale[0]["projected_rows"] == 750_000
        assert projected.projections_at_scale[1]["scale_factor"] == "100x"
        assert projected.projections_at_scale[1]["projected_rows"] == 7_500_000

        # Verify serialization dict contains both keys
        as_dict = result.to_dict()
        assert "current_measured_performance" in as_dict
        assert "projected_scalability_risk" in as_dict
        assert as_dict["current_measured_performance"]["execution_time_ms"] == 42.5
        assert as_dict["projected_scalability_risk"]["risk_level"] == "HIGH"

    def test_defensive_phrasing_guarantee(self):
        """CRITICAL REQUIREMENT (Section 30): Verify non-deterministic language ('may', 'could', 'risk') and no guarantees."""
        result = evaluate_scalability(
            table_cardinality=120_000,
            scan_type="Seq Scan",
            estimated_cost=3500.0,
            query_frequency=12.0,
            index_present=False,
            selectivity=0.01,
            table_name="logs",
        )

        summary = result.projected_scalability_risk.projection_summary.lower()
        # Must contain probabilistic / risk wording
        assert any(word in summary for word in ("may", "could", "risk", "potential"))

        # Must NEVER state certainty or guaranteed failure
        forbidden_phrases = ["will fail", "will crash", "definitely", "guaranteed to", "will timeout"]
        for phrase in forbidden_phrases:
            assert phrase not in summary

        # Check projections at scale wording
        for proj in result.projected_scalability_risk.projections_at_scale:
            impact = proj["potential_impact"].lower()
            assert any(word in impact for word in ("may", "could", "approximately"))
            for phrase in forbidden_phrases:
                assert phrase not in impact

    def test_with_execution_plan_result_instance(self):
        """Verify evaluate_scalability works with ExecutionPlanResult object."""
        plan = ExecutionPlanResult(
            query="SELECT * FROM products WHERE sku = 'XYZ123'",
            is_select=True,
            analyze_executed=True,
            startup_cost=0.0,
            estimated_rows=1,
            total_cost=2500.0,
            execution_time_ms=35.0,
            scans=[
                ScanNodeInfo(
                    node_type="Seq Scan",
                    relation_name="products",
                    rows_estimated=1,
                    total_cost=2500.0,
                )
            ],
            raw_plan={},
        )

        result = evaluate_scalability(
            table_cardinality=80_000,
            execution_plan=plan,
            index_present=False,
            table_name="products",
        )

        assert result.current_measured_performance.scan_type == "Seq Scan"
        assert result.current_measured_performance.estimated_cost == 2500.0
        assert result.current_measured_performance.execution_time_ms == 35.0
        assert result.projected_scalability_risk.risk_level == ScalabilityRiskLevel.HIGH
