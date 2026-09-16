"""Project Request and Response Validation Schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class PostgresConnectionConfig(BaseModel):
    """Configuration for connecting to target database to run EXPLAIN plans."""
    host: str = Field(min_length=1, max_length=255, description="Database hostname or IP")
    port: int = Field(default=5432, ge=1, le=65535, description="PostgreSQL listening port")
    database: str = Field(min_length=1, max_length=63, description="Database name")
    user: str = Field(min_length=1, max_length=63, description="Database user (read-only recommended)")
    password: str = Field(min_length=1, description="Database password")
    ssl_mode: str | None = Field(default=None, description="SSL connection mode (disable, require, verify-full)")

    model_config = ConfigDict(extra="forbid")


class ProjectCreateRequest(BaseModel):
    """Payload to initialize a new project."""
    name: str = Field(min_length=1, max_length=255, description="Project name")
    description: str | None = Field(default=None, max_length=2000, description="Project description")
    postgres_connection_config: PostgresConnectionConfig | None = Field(
        default=None,
        description="Target database connection parameters (will be encrypted at rest with Fernet)"
    )

    model_config = ConfigDict(extra="forbid")


class ProjectUpdateRequest(BaseModel):
    """Payload to update an existing project."""
    name: str | None = Field(default=None, min_length=1, max_length=255, description="Updated project name")
    description: str | None = Field(default=None, max_length=2000, description="Updated project description")
    postgres_connection_config: PostgresConnectionConfig | None = Field(
        default=None,
        description="Target database connection parameters"
    )

    model_config = ConfigDict(extra="forbid")


class ProjectCreateResponse(BaseModel):
    """Project creation response returning the plaintext API key ONLY ONCE."""
    id: str
    name: str
    description: str | None
    api_key: str = Field(
        description="High-entropy project API key. WARNING: Store this key safely. It is shown only once."
    )
    warning: str = "This API key will never be displayed again. Store it securely in your CLI config."
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MaskedPostgresConfig(BaseModel):
    """Masked Postgres configuration exposed to clients. NEVER includes password."""
    host: str
    port: int = 5432
    database: str
    user: str
    ssl_mode: str | None = None

    model_config = ConfigDict(from_attributes=True, extra="ignore")


class ProjectResponse(BaseModel):
    """Public project details. NEVER returns raw API key, API key hash, or DB passwords."""
    id: str
    name: str
    description: str | None
    owner_id: str | None
    created_at: datetime
    postgres_connection_config: MaskedPostgresConfig | None = None

    model_config = ConfigDict(from_attributes=True)


class ProjectRegisterRequest(BaseModel):
    """Payload to bootstrap a new project from CLI."""
    name: str = Field(min_length=1, max_length=100, description="Project name")
    description: str | None = Field(default=None, max_length=2000, description="Optional description")

    model_config = ConfigDict(extra="forbid")


class ProjectRegisterResponse(BaseModel):
    """Registration response returning the plaintext API key ONCE."""
    project_id: str
    api_key: str
    id: str | None = None
    name: str | None = None

    model_config = ConfigDict(from_attributes=True)

