"""Initial GeoInsight production schema.

Revision ID: 0001
Revises:
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))

    op.create_table(
        "administrative_regions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("country_id", sa.String(), nullable=False),
        sa.Column("parent_id", sa.String(), nullable=True),
        sa.Column("level", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("normalized_name", sa.String(), nullable=False),
        sa.Column("iso_code", sa.String(), nullable=True),
        sa.Column("census_code", sa.String(), nullable=True),
        sa.Column("dataset_version", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("valid_geometry", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("environmental_coverage", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("geometry", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    if bind.dialect.name == "postgresql":
        bind.execute(text(
            "ALTER TABLE administrative_regions "
            "ADD COLUMN IF NOT EXISTS spatial_geometry geometry(Geometry,4326)"
        ))
        bind.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_administrative_spatial "
            "ON administrative_regions USING GIST (spatial_geometry)"
        ))
    op.create_table(
        "environmental_observations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("indicator", sa.String(), nullable=False),
        sa.Column("period_start", sa.String(), nullable=False),
        sa.Column("period_end", sa.String(), nullable=False),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("methodology", sa.String(), nullable=True),
        sa.Column("dataset_version", sa.String(), nullable=False),
        sa.Column("acquired_at", sa.String(), nullable=True),
        sa.Column("processed_at", sa.String(), nullable=False),
        sa.Column("provenance_json", sa.Text(), nullable=True),
    )
    op.create_table(
        "model_artifacts",
        sa.Column("version", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("artifact_path", sa.String(), nullable=True),
        sa.Column("metrics_json", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "conversation",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("district_id", sa.String(), nullable=True),
        sa.Column("state_id", sa.String(), nullable=True),
        sa.Column("month", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_table(
        "conversation_message",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("conversation_id", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tools_json", sa.Text(), nullable=True),
        sa.Column("sources_json", sa.Text(), nullable=True),
        sa.Column("fallback", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("idx_observation_district_indicator", "environmental_observations", ["district_id", "indicator"])
    op.create_index("idx_observation_period", "environmental_observations", ["period_start", "period_end"])
    op.create_index("idx_conversation_user", "conversation", ["user_id"])
    op.create_index("idx_message_conversation", "conversation_message", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("idx_message_conversation", table_name="conversation_message")
    op.drop_index("idx_conversation_user", table_name="conversation")
    op.drop_index("idx_observation_period", table_name="environmental_observations")
    op.drop_index("idx_observation_district_indicator", table_name="environmental_observations")
    op.drop_table("conversation_message")
    op.drop_table("conversation")
    op.drop_table("model_artifacts")
    op.drop_table("environmental_observations")
    op.drop_table("administrative_regions")
