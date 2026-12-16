"""ingest batches and priority notifications

Revision ID: a1c4e2f9d8b1
Revises: 5b69dc8cb7c6
Create Date: 2026-12-16
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1c4e2f9d8b1"
down_revision: Union[str, Sequence[str], None] = "5b69dc8cb7c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ingest_batches",
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("filename", sa.String(255)),
        sa.Column("rows_received", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rows_inserted", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rows_skipped", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rows_flagged", sa.Integer, nullable=False, server_default="0"),
        sa.Column("warnings", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "notifications",
        sa.Column("notification_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("machine_id", sa.String(100), sa.ForeignKey("machines.machine_id"), nullable=False),
        sa.Column("component_id", sa.String(100), sa.ForeignKey("components.component_id"), nullable=False),
        sa.Column("priority", sa.String(2), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("reasons", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("respond_within_hours", sa.Float),
        sa.Column("first_event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurrences", sa.Integer, nullable=False, server_default="1"),
        sa.Column("risk_score", sa.Float),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("acknowledged_by", sa.String(100)),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("snoozed_until", sa.DateTime(timezone=True)),
        sa.Column("note", sa.Text),
        sa.Column("backfilled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("delivered", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("dedupe_key", name="uq_notification_dedupe"),
        sa.CheckConstraint("priority IN ('P1','P2','P3','P4')", name="ck_notification_priority"),
        sa.CheckConstraint("status IN ('OPEN','ACKNOWLEDGED','SNOOZED','RESOLVED','SUPERSEDED')", name="ck_notification_status"),
    )
    op.create_index("idx_notifications_open", "notifications", ["status", "priority", "last_event_at"])
    op.create_index("idx_notifications_component", "notifications", ["component_id", "last_event_at"])


def downgrade() -> None:
    op.drop_index("idx_notifications_component", table_name="notifications")
    op.drop_index("idx_notifications_open", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("ingest_batches")
