"""Phase 4 India intelligence persistence.

Revision ID: 20260815_0004
Revises: 20260810_0003
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260815_0004"
down_revision: str | None = "20260810_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "corporate_announcements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider_announcement_id", sa.String(160), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("company", sa.String(160), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("source_reference", sa.String(512), nullable=False),
        sa.Column("attachment_reference", sa.String(512)),
        sa.Column("materiality", sa.String(16), nullable=False),
        sa.Column("affected_segments", sa.JSON(), nullable=False),
        sa.Column("estimated_financial_impact", sa.Numeric(24, 8)),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("quality", sa.String(16), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "provider_announcement_id",
            "source",
            name="uq_corporate_announcement_provider",
        ),
    )
    op.create_index(
        "ix_corporate_announcement_symbol_time",
        "corporate_announcements",
        ["symbol", "published_at"],
    )

    op.create_table(
        "india_market_states",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("market", sa.String(24), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("data_quality", sa.String(16), nullable=False),
        sa.Column("state_payload", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("market", "engine_version", name="uq_india_market_state_version"),
    )
    op.create_index("ix_india_market_state_asof", "india_market_states", ["market", "as_of"])

    op.create_table(
        "india_breadth_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("universe", sa.String(64), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("coverage_percent", sa.Numeric(8, 2), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("universe", "engine_version", name="uq_india_breadth_version"),
    )
    op.create_index("ix_india_breadth_asof", "india_breadth_snapshots", ["universe", "as_of"])

    op.create_table(
        "sector_rotation_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("market", sa.String(24), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("market", "engine_version", name="uq_sector_rotation_version"),
    )
    op.create_index("ix_sector_rotation_asof", "sector_rotation_snapshots", ["market", "as_of"])

    op.create_table(
        "relative_strength_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("score", sa.Integer()),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("instrument_id", "engine_version", name="uq_relative_strength_version"),
    )
    op.create_index(
        "ix_relative_strength_asof",
        "relative_strength_snapshots",
        ["instrument_id", "as_of"],
    )


def downgrade() -> None:
    for table in (
        "relative_strength_snapshots",
        "sector_rotation_snapshots",
        "india_breadth_snapshots",
        "india_market_states",
        "corporate_announcements",
    ):
        op.drop_table(table)
