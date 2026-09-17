"""Make query_executions.analysis_run_id nullable for unassigned telemetry.

Revision ID: 002_qe_nullable_run_id
Revises: 001_initial_analyzer_schema
Create Date: 2026-09-17 10:30:00.000000
"""

from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_qe_nullable_run_id"
down_revision: Union[str, None] = "001_initial_analyzer_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "query_executions",
        "analysis_run_id",
        existing_type=sa.String(length=36),
        nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "query_executions",
        "analysis_run_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )
