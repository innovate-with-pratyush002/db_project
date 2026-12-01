"""SQLAlchemy ORM Models for the Analyzer Internal Database.

Stores projects, analysis runs, captured query patterns, execution telemetry,
deterministic findings, remediation recommendations, and LLM explanations.
"""

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, EncryptedJSON


# ==============================================================================
# Enums
# ==============================================================================
class AnalysisStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class FindingType(str, enum.Enum):
    N_PLUS_ONE = "N_PLUS_ONE"
    MISSING_INDEX = "MISSING_INDEX"
    SEQUENTIAL_SCAN = "SEQUENTIAL_SCAN"
    EXPENSIVE_JOIN = "EXPENSIVE_JOIN"
    REPEATED_QUERY = "REPEATED_QUERY"
    LONG_TRANSACTION = "LONG_TRANSACTION"
    DEADLOCK_RISK = "DEADLOCK_RISK"
    EXCESSIVE_FETCH = "EXCESSIVE_FETCH"


class FindingSeverity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# ==============================================================================
# 0. User Model (Dashboard Authentication)
# ==============================================================================
class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ==============================================================================
# 1. Project Model
# ==============================================================================
class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # CRITICAL SECURITY REQUIREMENT: Stored encrypted at rest using Fernet
    postgres_connection_config: Mapped[dict[str, Any] | None] = mapped_column(
        EncryptedJSON, nullable=True
    )

    api_key_hash: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    owner_id: Mapped[str | None] = mapped_column(String(255), nullable=True, default="default_user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Cascading relationships
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="project", cascade="all, delete-orphan"
    )
    queries: Mapped[list["Query"]] = relationship(
        "Query", back_populates="project", cascade="all, delete-orphan"
    )


# ==============================================================================
# 2. AnalysisRun Model
# ==============================================================================
# Association table: many-to-many relationship between analysis runs and findings
analysis_run_findings = Table(
    "analysis_run_findings",
    Base.metadata,
    Column(
        "analysis_run_id",
        String(36),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    ),
    Column(
        "finding_id",
        String(36),
        ForeignKey("findings.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    ),
    Column(
        "created_at",
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    ),
)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, name="analysis_status_enum", native_enum=False),
        default=AnalysisStatus.PENDING,
        nullable=False,
        index=True
    )
    total_queries_analyzed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    health_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    report_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="analysis_runs")
    query_executions: Mapped[list["QueryExecution"]] = relationship(
        "QueryExecution", back_populates="analysis_run", cascade="all, delete-orphan"
    )
    findings: Mapped[list["Finding"]] = relationship(
        "Finding", back_populates="analysis_run", cascade="all, delete-orphan"
    )
    associated_findings: Mapped[list["Finding"]] = relationship(
        "Finding",
        secondary=analysis_run_findings,
        back_populates="associated_runs",
        lazy="selectin",
    )


# ==============================================================================
# 3. Query Model (Normalized Pattern Catalog)
# ==============================================================================
class Query(Base):
    __tablename__ = "queries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    normalized_pattern: Mapped[str] = mapped_column(Text, nullable=False)
    raw_example: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Relationships
    project: Mapped["Project"] = relationship("Project", back_populates="queries")
    executions: Mapped[list["QueryExecution"]] = relationship(
        "QueryExecution", back_populates="query", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_queries_project_pattern", "project_id", "normalized_pattern", mysql_length=255),
    )


# ==============================================================================
# 4. QueryExecution Model (Execution Instance Telemetry)
# ==============================================================================
class QueryExecution(Base):
    __tablename__ = "query_executions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    query_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("queries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analysis_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    execution_time_ms: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    call_location_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    call_location_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transaction_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)

    # Relationships
    query: Mapped["Query"] = relationship("Query", back_populates="executions")
    analysis_run: Mapped["AnalysisRun | None"] = relationship("AnalysisRun", back_populates="query_executions")


# ==============================================================================
# 5. Finding Model
# ==============================================================================
class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    analysis_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[FindingType] = mapped_column(
        Enum(FindingType, name="finding_type_enum", native_enum=False),
        nullable=False,
        index=True
    )
    severity: Mapped[FindingSeverity] = mapped_column(
        Enum(FindingSeverity, name="finding_severity_enum", native_enum=False),
        nullable=False,
        index=True
    )
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    line_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    # Relationships
    analysis_run: Mapped["AnalysisRun"] = relationship("AnalysisRun", back_populates="findings")
    associated_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun",
        secondary=analysis_run_findings,
        back_populates="associated_findings",
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        "Recommendation", back_populates="finding", cascade="all, delete-orphan"
    )
    ai_explanations: Mapped[list["AIExplanation"]] = relationship(
        "AIExplanation", back_populates="finding", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_findings_run_type_severity", "analysis_run_id", "type", "severity"),
    )


# ==============================================================================
# 6. Recommendation Model
# ==============================================================================
class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommendation_text: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    finding: Mapped["Finding"] = relationship("Finding", back_populates="recommendations")


# ==============================================================================
# 7. AIExplanation Model
# ==============================================================================
class AIExplanation(Base):
    __tablename__ = "ai_explanations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    impact_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Relationships
    finding: Mapped["Finding"] = relationship("Finding", back_populates="ai_explanations")
