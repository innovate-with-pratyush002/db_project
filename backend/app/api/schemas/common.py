"""Common Reusable Schemas (Pagination, Generic Responses)."""

from typing import Generic, TypeVar
from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PaginationParams(BaseModel):
    """Query parameter model for limit/offset pagination."""

    limit: int = Field(default=50, ge=1, le=100, description="Max number of records to return")
    offset: int = Field(default=0, ge=0, description="Offset index for pagination")

    model_config = ConfigDict(extra="forbid")


class PaginatedResponse(BaseModel, Generic[T]):
    """Standardized envelope for paginated collections."""

    items: list[T] = Field(description="Page items")
    total: int = Field(ge=0, description="Total matching items count")
    limit: int = Field(ge=1, description="Page limit")
    offset: int = Field(ge=0, description="Page offset")

    model_config = ConfigDict(from_attributes=True)
