"""Application Configuration via Pydantic Settings.

Loads environment variables safely and enforces strict production security
checks so that missing secrets or insecure wildcard CORS cannot be deployed.
"""

from typing import Any
from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application Metadata
    PROJECT_NAME: str = "db-analyzer"
    VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"

    # Environment
    ENVIRONMENT: str = Field(default="development", description="development, staging, production, or test")
    DEBUG: bool = Field(default=False)
    LOG_LEVEL: str = Field(default="INFO")

    # Analyzer Internal Database URL (PostgreSQL)
    # Accepts DATABASE_URL or ANALYZER_DATABASE_URL
    DATABASE_URL: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DATABASE_URL", "ANALYZER_DATABASE_URL"),
        description="Async connection URL for analyzer database (postgresql+asyncpg://...)"
    )
    ANALYZER_DATABASE_URL: str | None = Field(default=None)

    # Authentication & JWT Secrets
    # Accepts JWT_SECRET or JWT_SECRET_KEY
    JWT_SECRET: str | None = Field(
        default=None,
        validation_alias=AliasChoices("JWT_SECRET", "JWT_SECRET_KEY"),
        description="Cryptographic secret key for signing JWT tokens. Minimum 32 chars in production."
    )
    JWT_SECRET_KEY: str | None = Field(default=None)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440 # 24 hours

    # Dedicated Secret for Magic-Link Report Tokens (separate from login tokens)
    REPORT_LINK_SECRET: str | None = Field(
        default=None,
        description="Dedicated cryptographic secret for signing magic-link report tokens."
    )
    DASHBOARD_BASE_URL: str = Field(
        default="http://localhost:3000",
        description="Base URL for the frontend dashboard report view"
    )

    # AI / LLM Configuration
    # Accepts AI_API_KEY or LLM_API_KEY
    AI_API_KEY: str | None = Field(
        default=None,
        validation_alias=AliasChoices("AI_API_KEY", "LLM_API_KEY"),
        description="API key for Gemini / OpenAI LLM engine"
    )
    LLM_API_KEY: str | None = Field(default=None)
    LLM_PROVIDER: str = "gemini"
    LLM_MODEL: str = "gemini-1.5-flash"
    LLM_BASE_URL: str = Field(
        default="https://api.openai.com/v1",
        description="Base URL for OpenAI-compatible LLM endpoint"
    )
    LLM_TIMEOUT_SECONDS: float = Field(default=30.0, description="HTTP timeout for LLM requests")
    LLM_MAX_RETRIES: int = Field(default=3, description="Maximum retries for 429/5xx LLM errors")

    # CORS Allowed Origins
    # Accepts comma-separated list or JSON array
    ALLOWED_ORIGINS: list[str] | str = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "BACKEND_CORS_ORIGINS"),
        description="Allowed CORS origin domains"
    )

    # Target Database Credentials Encryption Key (Fernet 32-byte urlsafe base64)
    # Stored encrypted in projects.postgres_connection_config
    DB_ENCRYPTION_KEY: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DB_ENCRYPTION_KEY", "ENCRYPTION_KEY"),
        description="Fernet key for encrypting target database connection configurations at rest."
    )

    # Health Score Formula Configuration
    HEALTH_SCORE_BASE: int = Field(default=100, description="Base score before deduction penalties")
    HEALTH_SCORE_PENALTY_HIGH: int = Field(default=8, description="Deduction per HIGH severity finding")
    HEALTH_SCORE_PENALTY_MEDIUM: int = Field(default=4, description="Deduction per MEDIUM severity finding")
    HEALTH_SCORE_PENALTY_LOW: int = Field(default=1, description="Deduction per LOW severity finding")

    # Server Configuration
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            if v.strip().startswith("[") and v.strip().endswith("]"):
                import json
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        elif isinstance(v, list):
            return [str(origin).strip() for origin in v]
        return ["http://localhost:3000", "http://127.0.0.1:3000"]

    @model_validator(mode="after")
    def resolve_aliases_and_validate_production_security(self) -> "Settings":
        # Resolve aliases for DATABASE_URL
        if not self.DATABASE_URL and self.ANALYZER_DATABASE_URL:
            self.DATABASE_URL = self.ANALYZER_DATABASE_URL
        elif not self.DATABASE_URL:
            # Provide development fallback URL for local dev if not supplied
            self.DATABASE_URL = (
                "postgresql+asyncpg://analyzer_user:analyzer_dev_password@localhost:5432/analyzer_db"
            )

        # Resolve aliases for JWT_SECRET
        if not self.JWT_SECRET and self.JWT_SECRET_KEY:
            self.JWT_SECRET = self.JWT_SECRET_KEY

        # Resolve aliases for AI_API_KEY
        if not self.AI_API_KEY and self.LLM_API_KEY:
            self.AI_API_KEY = self.LLM_API_KEY

        # In non-production, supply a default dev key if none was provided
        is_production = self.ENVIRONMENT.lower() in ("production", "prod")

        if is_production:
            # 1. JWT Secret must be explicitly provided, cannot be a placeholder, >= 32 characters
            if not self.JWT_SECRET:
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: JWT_SECRET environment variable "
                    "must be provided in production."
                )
            if "replace" in self.JWT_SECRET.lower() or "secret" == self.JWT_SECRET.lower():
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: JWT_SECRET contains an insecure "
                    "placeholder value. Generate a strong key (e.g. `openssl rand -hex 32`)."
                )
            if len(self.JWT_SECRET) < 32:
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: JWT_SECRET must be at least "
                    "32 characters long in production."
                )

            # 2. Wildcard CORS is strictly forbidden in production
            if "*" in self.ALLOWED_ORIGINS:
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: Wildcard CORS origin '*' is strictly "
                    "disallowed in production. Specify exact allowed domains."
                )

            # 3. Database URL must not use default dummy credentials
            if "analyzer_dev_password" in (self.DATABASE_URL or ""):
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: Production DATABASE_URL must be "
                    "configured with strong non-default credentials."
                )

            # 4. Target DB Encryption key must be provided and not empty or placeholder
            if not self.DB_ENCRYPTION_KEY:
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: DB_ENCRYPTION_KEY must be "
                    "configured in production to encrypt target database credentials at rest."
                )
            if "replace" in self.DB_ENCRYPTION_KEY.lower():
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: DB_ENCRYPTION_KEY contains "
                    "a placeholder value."
                )

            # 5. Dedicated secret for magic-link report tokens
            if not self.REPORT_LINK_SECRET:
                raise ValueError(
                    "CRITICAL SECURITY CONFIGURATION ERROR: REPORT_LINK_SECRET must be "
                    "configured in production to sign magic-link report tokens."
                )
        else:
            # In development/test mode, fallback to dev secret if not provided
            if not self.JWT_SECRET:
                self.JWT_SECRET = "dev_only_insecure_jwt_secret_key_change_for_production_32chars"
            if not self.DB_ENCRYPTION_KEY:
                self.DB_ENCRYPTION_KEY = "K2JNEb4BSLdI-7Axj-63hf5Hu0b2hJZP3-2aF6N9e4c="
            if not self.REPORT_LINK_SECRET:
                self.REPORT_LINK_SECRET = "dev_only_report_link_secret_key_minimum_32_chars_long!"

        return self


settings = Settings()
