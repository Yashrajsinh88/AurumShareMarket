"""Phase 8 AI command-center audit context.

Revision ID: 20260819_0008
Revises: 20260818_0007
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260819_0008"
down_revision: str | None = "20260818_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("ai_analyses") as batch:
        batch.alter_column("instrument_id", existing_type=sa.Uuid(), nullable=True)
        batch.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch.add_column(
            sa.Column("question", sa.Text(), server_default="Legacy analysis", nullable=False)
        )
        batch.add_column(
            sa.Column("intent", sa.String(40), server_default="MARKET_SUMMARY", nullable=False)
        )
        batch.add_column(
            sa.Column("scope", sa.String(40), server_default="INSTRUMENT", nullable=False)
        )
        batch.add_column(
            sa.Column(
                "provider_status",
                sa.String(24),
                server_default="UNAVAILABLE",
                nullable=False,
            )
        )
        batch.add_column(
            sa.Column("data_freshness", sa.JSON(), server_default="{}", nullable=False)
        )
        batch.create_foreign_key(
            "fk_ai_analyses_user_id_users",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_ai_analysis_user_requested", ["user_id", "requested_at"])


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM ai_analyses WHERE instrument_id IS NULL"))
    with op.batch_alter_table("ai_analyses") as batch:
        batch.drop_index("ix_ai_analysis_user_requested")
        batch.drop_constraint("fk_ai_analyses_user_id_users", type_="foreignkey")
        batch.drop_column("data_freshness")
        batch.drop_column("provider_status")
        batch.drop_column("scope")
        batch.drop_column("intent")
        batch.drop_column("question")
        batch.drop_column("user_id")
        batch.alter_column("instrument_id", existing_type=sa.Uuid(), nullable=False)
