"""Append-only NIFTY ORB paper results.

Revision ID: 20261212_0013
Revises: 20261212_0012
"""

import sqlalchemy as sa

from alembic import op

revision = "20261212_0013"
down_revision = "20261212_0012"


def upgrade() -> None:
    op.create_table(
        "orb_paper_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("session", sa.Date(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.UniqueConstraint("session", "fingerprint", name="uq_orb_paper_transition"),
    )
    op.create_index("ix_orb_paper_log_time", "orb_paper_log", ["recorded_at"])


def downgrade() -> None:
    op.drop_table("orb_paper_log")
