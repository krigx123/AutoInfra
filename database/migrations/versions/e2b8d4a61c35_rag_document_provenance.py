"""RAG knowledge base: source and provenance metadata for technical_documents and document_chunks

Only the two RAG tables change; every new column is nullable, so existing rows stay valid.

Revision ID: e2b8d4a61c35
Revises: c7e3b5a90f12
Create Date: 2026-12-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e2b8d4a61c35"
down_revision: Union[str, Sequence[str], None] = "c7e3b5a90f12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DOC_COLUMNS = (
    ("source_type", sa.String(40)),
    ("source_name", sa.String(255)),
    ("document_type", sa.String(80)),
    ("document_url", sa.Text()),
    ("publication_date", sa.String(32)),
    ("verification_status", sa.Text()),
    ("equipment_type", sa.String(120)),
    ("bearing_type", sa.String(160)),
)


def upgrade() -> None:
    for name, type_ in DOC_COLUMNS:
        op.add_column("technical_documents", sa.Column(name, type_, nullable=True))
    op.add_column("technical_documents", sa.Column("provenance", postgresql.JSONB(), nullable=True))
    op.add_column("document_chunks", sa.Column("page_end", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("chunk_metadata", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("document_chunks", "chunk_metadata")
    op.drop_column("document_chunks", "page_end")
    op.drop_column("technical_documents", "provenance")
    for name, _ in reversed(DOC_COLUMNS):
        op.drop_column("technical_documents", name)
