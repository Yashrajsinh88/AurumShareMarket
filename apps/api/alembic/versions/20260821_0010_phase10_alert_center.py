"""Phase 10 unified alert center.

Revision ID: 20260821_0010
Revises: 20260820_0009
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260821_0010"
down_revision: str | None = "20260820_0009"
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
        "alert_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column("reference_id", sa.Uuid(), nullable=True),
        sa.Column("instrument", sa.String(64), nullable=True),
        sa.Column("alert_type", sa.String(48), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("message", sa.String(1000), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("payload", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "source_type", "reference_id", "alert_type", "instrument", name="uq_alert_event_dedup"
        ),
    )
    op.create_index(
        "ix_alert_event_status_triggered",
        "alert_events",
        ["source_type", "status", "triggered_at"],
    )
    op.create_index(
        "ix_alert_event_instrument_triggered", "alert_events", ["instrument", "triggered_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_alert_event_instrument_triggered", table_name="alert_events")
    op.drop_index("ix_alert_event_status_triggered", table_name="alert_events")
    op.drop_table("alert_events")
