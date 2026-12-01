"""Add analysis_run_findings many-to-many association table.

Revision ID: 003_add_analysis_run_findings
Revises: 002_qe_nullable_run_id
Create Date: 2026-09-18 10:00:00.000000
"""

from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003_add_analysis_run_findings"
down_revision: Union[str, None] = "002_qe_nullable_run_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "analysis_run_findings",
        sa.Column("analysis_run_id", sa.String(length=36), nullable=False),
        sa.Column("finding_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["analysis_run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("analysis_run_id", "finding_id"),
    )
    op.create_index(
        "ix_analysis_run_findings_analysis_run_id",
        "analysis_run_findings",
        ["analysis_run_id"],
        unique=False,
    )
    op.create_index(
        "ix_analysis_run_findings_finding_id",
        "analysis_run_findings",
        ["finding_id"],
        unique=False,
    )

    # Backfill existing findings into analysis_run_findings association table
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(
            "INSERT OR IGNORE INTO analysis_run_findings (analysis_run_id, finding_id) "
            "SELECT analysis_run_id, id FROM findings WHERE analysis_run_id IS NOT NULL;"
        )
    else:
        op.execute(
            "INSERT INTO analysis_run_findings (analysis_run_id, finding_id) "
            "SELECT analysis_run_id, id FROM findings WHERE analysis_run_id IS NOT NULL "
            "ON CONFLICT DO NOTHING;"
        )


def downgrade() -> None:
    op.drop_index("ix_analysis_run_findings_finding_id", table_name="analysis_run_findings")
    op.drop_index("ix_analysis_run_findings_analysis_run_id", table_name="analysis_run_findings")
    op.drop_table("analysis_run_findings")
