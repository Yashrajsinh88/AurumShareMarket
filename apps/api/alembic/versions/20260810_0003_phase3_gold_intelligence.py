"""Phase 3 Gold intelligence persistence.

Revision ID: 20260810_0003
Revises: 20260809_0002
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260810_0003"
down_revision: str | None = "20260809_0002"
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
        "macro_series",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("unit", sa.String(32)),
        sa.Column("frequency", sa.String(32), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_macro_series_code", "macro_series", ["code"], unique=True)
    op.create_index("ix_macro_series_source", "macro_series", ["source"])

    op.create_table(
        "macro_values",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "series_id",
            sa.Uuid(),
            sa.ForeignKey("macro_series.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(24, 8), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("quality", sa.String(16), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("series_id", "timestamp", "source", name="uq_macro_value_observation"),
    )
    op.create_index("ix_macro_value_series_timestamp", "macro_values", ["series_id", "timestamp"])
    op.create_index("ix_macro_values_freshness", "macro_values", ["freshness"])
    op.create_index("ix_macro_values_quality", "macro_values", ["quality"])

    op.create_table(
        "economic_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider_event_id", sa.String(128), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("importance", sa.String(16), nullable=False),
        sa.Column("previous", sa.Numeric(24, 8)),
        sa.Column("consensus", sa.Numeric(24, 8)),
        sa.Column("actual", sa.Numeric(24, 8)),
        sa.Column("affected_assets", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("quality", sa.String(16), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("provider_event_id", "source", name="uq_economic_event_provider"),
    )
    op.create_index(
        "ix_economic_event_scheduled_importance",
        "economic_events",
        ["scheduled_at", "importance"],
    )
    op.create_index("ix_economic_events_category", "economic_events", ["category"])
    op.create_index("ix_economic_events_status", "economic_events", ["status"])

    op.create_table(
        "gold_session_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("venue_date", sa.Date(), nullable=False),
        sa.Column("session", sa.String(24), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "instrument_id",
            "venue_date",
            "session",
            "engine_version",
            name="uq_gold_session_snapshot",
        ),
    )
    op.create_index(
        "ix_gold_session_instrument_date",
        "gold_session_snapshots",
        ["instrument_id", "venue_date", "session"],
    )

    op.create_table(
        "gold_market_states",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("data_quality", sa.String(16), nullable=False),
        sa.Column("state_payload", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("instrument_id", "engine_version", name="uq_gold_market_state_version"),
    )
    op.create_index(
        "ix_gold_market_state_instrument_asof",
        "gold_market_states",
        ["instrument_id", "as_of"],
    )

    op.create_table(
        "ai_analyses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Uuid(),
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("generation_mode", sa.String(24), nullable=False),
        sa.Column("model", sa.String(80)),
        sa.Column("prompt_version", sa.String(24), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(512)),
        *_timestamps(),
    )
    op.create_index(
        "ix_ai_analysis_instrument_requested",
        "ai_analyses",
        ["instrument_id", "requested_at"],
    )

    op.create_table(
        "ai_tool_calls",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "analysis_id",
            sa.Uuid(),
            sa.ForeignKey("ai_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(80), nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("tool_input", sa.JSON(), nullable=False),
        sa.Column("tool_output", sa.JSON(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_ai_tool_call_analysis_time", "ai_tool_calls", ["analysis_id", "called_at"])


def downgrade() -> None:
    for table in (
        "ai_tool_calls",
        "ai_analyses",
        "gold_market_states",
        "gold_session_snapshots",
        "economic_events",
        "macro_values",
        "macro_series",
    ):
        op.drop_table(table)
