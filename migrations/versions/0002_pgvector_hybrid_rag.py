"""Optional pgvector hybrid RAG schema.

Revision ID: 0002
Revises: 0001
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    op.create_table(
        "rag_document",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("section", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("embedding", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    bind.execute(text(
        "ALTER TABLE rag_document "
        "ADD COLUMN IF NOT EXISTS embedding_vector vector(1536)"
    ))
    bind.execute(text(
        "CREATE INDEX IF NOT EXISTS idx_rag_embedding "
        "ON rag_document USING ivfflat (embedding_vector vector_cosine_ops)"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_table("rag_document")
