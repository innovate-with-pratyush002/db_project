"""Initial schema migration for analyzer internal database.

Revision ID: 001_initial_analyzer_schema
Revises: 
Create Date: 2026-09-14 02:50:00.000000
"""

from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001_initial_analyzer_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 0. users table
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 1. projects table
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("postgres_connection_config", sa.Text(), nullable=True),
        sa.Column("api_key_hash", sa.String(length=255), nullable=True),
        sa.Column("owner_id", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_projects_name", "projects", ["name"])
    op.create_index("ix_projects_api_key_hash", "projects", ["api_key_hash"])

    # 2. analysis_runs table
    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="PENDING", nullable=False),
        sa.Column("total_queries_analyzed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("health_score", sa.Float(), nullable=True),
        sa.Column("report_url", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_runs_project_id", "analysis_runs", ["project_id"])
    op.create_index("ix_analysis_runs_started_at", "analysis_runs", ["started_at"])
    op.create_index("ix_analysis_runs_status", "analysis_runs", ["status"])

    # 3. queries table
    op.create_table(
        "queries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("normalized_pattern", sa.Text(), nullable=False),
        sa.Column("raw_example", sa.Text(), nullable=True),
        sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_queries_project_id", "queries", ["project_id"])
    op.create_index("idx_queries_project_pattern", "queries", ["project_id", "normalized_pattern"])

    # 4. query_executions table
    op.create_table(
        "query_executions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("query_id", sa.String(length=36), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), nullable=False),
        sa.Column("execution_time_ms", sa.Float(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("call_location_file", sa.String(length=500), nullable=True),
        sa.Column("call_location_line", sa.Integer(), nullable=True),
        sa.Column("transaction_id", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["query_id"], ["queries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_query_executions_query_id", "query_executions", ["query_id"])
    op.create_index("ix_query_executions_analysis_run_id", "query_executions", ["analysis_run_id"])
    op.create_index("ix_query_executions_timestamp", "query_executions", ["timestamp"])
    op.create_index("ix_query_executions_transaction_id", "query_executions", ["transaction_id"])

    # 5. findings table
    op.create_table(
        "findings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("file_path", sa.String(length=500), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_findings_analysis_run_id", "findings", ["analysis_run_id"])
    op.create_index("ix_findings_type", "findings", ["type"])
    op.create_index("ix_findings_severity", "findings", ["severity"])
    op.create_index("ix_findings_created_at", "findings", ["created_at"])
    op.create_index("idx_findings_run_type_severity", "findings", ["analysis_run_id", "type", "severity"])

    # 6. recommendations table
    op.create_table(
        "recommendations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("finding_id", sa.String(length=36), nullable=False),
        sa.Column("recommendation_text", sa.Text(), nullable=False),
        sa.Column("suggested_code", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recommendations_finding_id", "recommendations", ["finding_id"])

    # 7. ai_explanations table
    op.create_table(
        "ai_explanations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("finding_id", sa.String(length=36), nullable=False),
        sa.Column("explanation_text", sa.Text(), nullable=False),
        sa.Column("impact_text", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_explanations_finding_id", "ai_explanations", ["finding_id"])


def downgrade() -> None:
    op.drop_table("ai_explanations")
    op.drop_table("recommendations")
    op.drop_table("findings")
    op.drop_table("query_executions")
    op.drop_table("queries")
    op.drop_table("analysis_runs")
    op.drop_table("projects")
    op.drop_table("users")
