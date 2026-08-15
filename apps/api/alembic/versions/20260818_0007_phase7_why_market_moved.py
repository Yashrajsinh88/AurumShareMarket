"""Phase 7 why-market-moved attribution persistence.

Revision ID: 20260818_0007
Revises: 20260817_0006
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260818_0007"
down_revision: str | None = "20260817_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "why_moved_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("window", sa.String(16), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("availability", sa.String(16), nullable=False),
        sa.Column("evidence_quality", sa.String(16), nullable=False),
        sa.Column("attribution_confidence", sa.Integer(), nullable=False),
        sa.Column("evidence_completeness", sa.Integer(), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "instrument_id",
            "window",
            "as_of",
            "engine_version",
            name="uq_why_moved_snapshot_observation",
        ),
    )
    op.create_index(
        "ix_why_moved_instrument_window_asof",
        "why_moved_snapshots",
        ["instrument_id", "window", "as_of"],
    )
    op.create_index(
        "ix_why_moved_quality_asof",
        "why_moved_snapshots",
        ["evidence_quality", "as_of"],
    )


def downgrade() -> None:
    op.drop_table("why_moved_snapshots")
