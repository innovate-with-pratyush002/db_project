"""Analysis Run Request and Response Validation Schemas."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class AnalysisTriggerResponse(BaseModel):
    """Immediate response after queuing or evaluating an analysis run."""

    analysis_run_id: str | None = None
    id: str | None = None
    project_id: str
    status: str
    message: str
    new_queries_found: bool = True
    unassigned_queries_count: int = 0
    previous_run_id: str | None = None
    previous_report_url: str | None = None

    model_config = ConfigDict(from_attributes=True)


class AnalysisRunResponse(BaseModel):
    """Detailed telemetry and health status of an analysis run."""

    id: str
    project_id: str
    status: str
    health_score: float | None = None
    total_queries_analyzed: int = 0
    started_at: datetime
    completed_at: datetime | None = None
    findings_count: int | None = None
    dashboard_url: str | None = None
    report_url: str | None = None
    findings_summary: dict[str, int] | None = None

    model_config = ConfigDict(from_attributes=True)


class AnalysisRunSummaryResponse(BaseModel):
    """Summary item for listing analysis runs."""

    id: str
    project_id: str
    status: str
    health_score: float | None = None
    total_queries_analyzed: int = 0
    started_at: datetime
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


from app.api.schemas.findings import FindingDetailResponse


class PublicReportResponse(BaseModel):
    """Unauthenticated read-only response for magic-link report view."""

    run_id: str
    project_id: str
    status: str
    health_score: float | None = None
    total_queries_analyzed: int = 0
    started_at: datetime
    completed_at: datetime | None = None
    findings_count: int = 0
    findings_summary: dict[str, int] = Field(default_factory=dict)
    findings: list[FindingDetailResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
