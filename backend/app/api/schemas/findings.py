"""Finding, Recommendation, and AI Explanation Validation Schemas."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from app.database.models import FindingSeverity, FindingType


class FindingStatusUpdateRequest(BaseModel):
    """Schema for updating finding resolution status."""

    status: str = Field(..., pattern="^(OPEN|RESOLVED|IGNORED)$")


class RecommendationResponse(BaseModel):
    """Actionable remediation recommendation."""

    id: str
    finding_id: str
    recommendation_text: str
    suggested_code: str | None = None

    model_config = ConfigDict(from_attributes=True)


class AIExplanationResponse(BaseModel):
    """AI-generated junior-friendly explanation and impact assessment."""

    id: str
    finding_id: str
    explanation_text: str
    impact_text: str | None = None
    generated_at: datetime
    model_used: str | None = None

    model_config = ConfigDict(from_attributes=True)


class FindingSummaryResponse(BaseModel):
    """Summary item for listing findings."""

    id: str
    analysis_run_id: str
    type: FindingType
    severity: FindingSeverity
    file_path: str | None = None
    line_number: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FindingDetailResponse(BaseModel):
    """Complete finding details with structured telemetry, recommendations, and AI explanation."""

    id: str
    analysis_run_id: str
    type: FindingType
    severity: FindingSeverity
    file_path: str | None = None
    line_number: int | None = None
    details_json: dict[str, Any] | None = None
    created_at: datetime
    recommendations: list[RecommendationResponse] = Field(default_factory=list)
    ai_explanations: list[AIExplanationResponse] = Field(default_factory=list)
    explanation: str | None = Field(default=None, description="Primary AI explanation text if generated")
    recommendation: str | None = Field(default=None, description="Primary remediation recommendation text if generated")

    model_config = ConfigDict(from_attributes=True)
