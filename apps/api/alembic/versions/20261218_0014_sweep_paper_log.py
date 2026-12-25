"""Append-only Sweep paper transitions."""

import sqlalchemy as sa

from alembic import op

revision = "20261218_0014"
down_revision = "20261212_0013"


def upgrade() -> None:
    op.create_table(
        "sweep_paper_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session", sa.Date(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.UniqueConstraint("session", "sequence", name="uq_sweep_session_sequence"),
    )
    op.create_index("ix_sweep_paper_session", "sweep_paper_log", ["session", "sequence"])


def downgrade() -> None:
    op.drop_table("sweep_paper_log")
