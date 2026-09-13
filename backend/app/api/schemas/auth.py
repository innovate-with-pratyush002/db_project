"""Authentication and User Request/Response Validation Schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserLoginRequest(BaseModel):
    """Login payload with strict field forbidding."""
    email: EmailStr = Field(description="Registered user email address")
    password: str = Field(min_length=8, max_length=128, description="Account password")

    model_config = ConfigDict(extra="forbid")


class UserCreateRequest(BaseModel):
    """User registration payload."""
    email: EmailStr = Field(description="User email address")
    password: str = Field(min_length=8, max_length=128, description="Account password (min 8 characters)")

    model_config = ConfigDict(extra="forbid")


class UserResponse(BaseModel):
    """Public user profile response."""
    id: str
    email: EmailStr
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    """Access token response payload."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Token validity duration in seconds (900s / 15m)")


class RefreshTokenRequest(BaseModel):
    """Optional JSON body fallback for refresh token if cookies unavailable."""
    refresh_token: str | None = Field(default=None, description="Long-lived JWT refresh token")

    model_config = ConfigDict(extra="forbid")
