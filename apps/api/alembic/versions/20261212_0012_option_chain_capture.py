"""Point-in-time option chain snapshots for forward research.

Revision ID: 20261212_0012
Revises: 20261210_0011
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261212_0012"
down_revision: str | None = "20261210_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "option_chain_captures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("underlying_key", sa.String(100), nullable=False),
        sa.Column("expiry", sa.Date(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("quote_time_status", sa.String(24), nullable=False),
        sa.Column("contracts_saved", sa.Integer(), nullable=False),
        sa.Column("contracts_skipped", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_option_capture_symbol_time", "option_chain_captures", ["symbol", "observed_at"]
    )
    op.create_table(
        "option_quote_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "capture_id",
            sa.Uuid(),
            sa.ForeignKey("option_chain_captures.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("contract_key", sa.String(100), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expiry", sa.Date(), nullable=False),
        sa.Column("strike", sa.Numeric(18, 4), nullable=False),
        sa.Column("side", sa.String(2), nullable=False),
        sa.Column("spot", sa.Numeric(18, 4), nullable=False),
        sa.Column("bid", sa.Numeric(18, 4), nullable=False),
        sa.Column("ask", sa.Numeric(18, 4), nullable=False),
        sa.Column("bid_qty", sa.Integer(), nullable=False),
        sa.Column("ask_qty", sa.Integer(), nullable=False),
        sa.Column("ltp", sa.Numeric(18, 4)),
        sa.Column("volume", sa.Integer()),
        sa.Column("oi", sa.Integer()),
        sa.Column("delta", sa.Numeric(12, 8)),
        sa.Column("iv", sa.Numeric(12, 6)),
        sa.UniqueConstraint("capture_id", "contract_key", name="uq_option_capture_contract"),
    )
    op.create_index(
        "ix_option_contract_time", "option_quote_snapshots", ["contract_key", "observed_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_option_contract_time", table_name="option_quote_snapshots")
    op.drop_table("option_quote_snapshots")
    op.drop_index("ix_option_capture_symbol_time", table_name="option_chain_captures")
    op.drop_table("option_chain_captures")
