"""incident reports: every generated report is stored (implementation plan: diagnosis_reports)

Revision ID: c7e3b5a90f12
Revises: a1c4e2f9d8b1
Create Date: 2026-12-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c7e3b5a90f12"
down_revision: Union[str, Sequence[str], None] = "a1c4e2f9d8b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incident_reports",
        sa.Column("report_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("machine_id", sa.String(100), sa.ForeignKey("machines.machine_id"), nullable=False),
        sa.Column("component_id", sa.String(100), sa.ForeignKey("components.component_id"), nullable=False),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fault_code", sa.String(60)),
        sa.Column("fault_hypothesis", sa.Text),
        sa.Column("confidence", sa.Float),
        sa.Column("risk_score", sa.Float),
        sa.Column("risk_level", sa.String(20)),
        sa.Column("iso_zone", sa.String(30)),
        sa.Column("human_review_required", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("provider", sa.String(120)),
        sa.Column("report", postgresql.JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_reports_component_time", "incident_reports", ["component_id", "event_timestamp"])


def downgrade() -> None:
    op.drop_index("idx_reports_component_time", table_name="incident_reports")
    op.drop_table("incident_reports")
