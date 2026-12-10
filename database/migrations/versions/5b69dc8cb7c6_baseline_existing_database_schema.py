"""baseline existing database schema

Revision ID: 5b69dc8cb7c6
Revises: 
Create Date: 2026-11-12 21:38:44.019405

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5b69dc8cb7c6'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "schema.sql"


def upgrade() -> None:
    """Apply baseline 3NF PostgreSQL schema from schema.sql."""
    sql_text = SCHEMA_PATH.read_text(encoding="utf-8")
    for statement in sql_text.split(";"):
        stmt = statement.strip()
        if stmt:
            op.execute(sa.text(stmt))


def downgrade() -> None:
    """Drop baseline tables in reverse foreign-key order."""
    tables = [
        "document_chunks",
        "technical_documents",
        "maintenance_records",
        "anomaly_events",
        "sensor_mappings",
        "sensors",
        "components",
        "machines",
        "factories",
    ]
    for table in tables:
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table} CASCADE"))
