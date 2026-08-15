"""Phase 6 setup scanner persistence.

Revision ID: 20260817_0006
Revises: 20260816_0005
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260817_0006"
down_revision: str | None = "20260816_0005"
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
        "setup_candidates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("market", sa.String(16), nullable=False),
        sa.Column("setup_type", sa.String(48), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("quality_score", sa.Integer(), nullable=False),
        sa.Column("evidence_completeness", sa.Integer(), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("scoring_profile", sa.String(40), nullable=False),
        sa.Column("current_snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "instrument_id", "engine_version", name="uq_setup_candidate_instrument_version"
        ),
    )
    op.create_index(
        "ix_setup_candidate_status_quality", "setup_candidates", ["status", "quality_score"]
    )
    op.create_index("ix_setup_candidate_market_asof", "setup_candidates", ["market", "as_of"])

    op.create_table(
        "setup_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "candidate_id",
            sa.Uuid(),
            sa.ForeignKey("setup_candidates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("quality_score", sa.Integer(), nullable=False),
        sa.Column("evidence_completeness", sa.Integer(), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "candidate_id", "as_of", "engine_version", name="uq_setup_snapshot_observation"
        ),
    )
    op.create_index(
        "ix_setup_snapshot_instrument_asof", "setup_snapshots", ["instrument_id", "as_of"]
    )
    op.create_index(
        "ix_setup_snapshot_status_quality",
        "setup_snapshots",
        ["status", "quality_score"],
    )


def downgrade() -> None:
    op.drop_table("setup_snapshots")
    op.drop_table("setup_candidates")
