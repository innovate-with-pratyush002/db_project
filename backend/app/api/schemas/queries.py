from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class IngestQueryItem(BaseModel):
    """Single captured query telemetry item from SDK."""

    raw_sql: str = Field(min_length=1, description="Raw captured SQL statement")
    parameters: Any = Field(default=None, description="Sanitized parameter values")
    execution_time_ms: float = Field(ge=0, description="Query execution duration in milliseconds")
    call_location_file: str | None = Field(default=None, description="Calling application source file")
    call_location_line: int | None = Field(default=None, description="Calling line number")
    transaction_id: str | None = Field(default=None, description="Transaction correlation identifier")
    timestamp: float | None = Field(default=None, description="Unix timestamp of query execution")

    model_config = ConfigDict(extra="forbid")


class IngestBatchRequest(BaseModel):
    """Batch of captured queries sent by the SDK."""

    queries: list[IngestQueryItem] = Field(min_length=1, description="Batch of captured queries")
    analysis_run_id: str | None = Field(default=None, description="Optional associated analysis run ID")

    model_config = ConfigDict(extra="forbid")


class QueryItemResponse(BaseModel):
    """Normalized query pattern catalog item with aggregated performance statistics."""

    id: str
    project_id: str
    normalized_pattern: str
    raw_example: str | None = None
    first_seen: datetime
    last_seen: datetime
    execution_count: int = 0
    total_execution_time_ms: float = 0.0
    avg_execution_time_ms: float = 0.0
    min_execution_time_ms: float = 0.0
    max_execution_time_ms: float = 0.0

    model_config = ConfigDict(from_attributes=True)


class QueryFilterParams(BaseModel):
    """Query filters for normalized query patterns."""

    search: str | None = Field(default=None, description="Substring search within normalized_pattern")
    min_avg_ms: float | None = Field(default=None, ge=0, description="Minimum average execution time in ms")

    model_config = ConfigDict(extra="forbid")
