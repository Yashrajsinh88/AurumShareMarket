"""Phase 2 deterministic market structure persistence.

Revision ID: 20260809_0002
Revises: 20260809_0001
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260809_0002"
down_revision: str | None = "20260809_0001"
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
    json_type = sa.JSON()
    numeric = sa.Numeric(24, 8)
    tables: list[tuple[str, list[sa.Column[object]], list[sa.Constraint]]] = [
        (
            "swing_points",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column("engine_event_id", sa.String(36), nullable=False),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("swing_type", sa.String(24), nullable=False),
                sa.Column("structure_class", sa.String(16), nullable=False),
                sa.Column("swing_label", sa.String(16), nullable=False),
                sa.Column("price", numeric, nullable=False),
                sa.Column("pivot_timestamp", sa.DateTime(timezone=True), nullable=False),
                sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("strength", sa.Integer(), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("metadata", json_type, nullable=False),
                *_timestamps(),
            ],
            [
                sa.UniqueConstraint(
                    "instrument_id", "timeframe", "engine_event_id", name="uq_swing_engine_event"
                )
            ],
        ),
        (
            "market_structure_states",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("external_structure", sa.String(32), nullable=False),
                sa.Column("internal_structure", sa.String(32), nullable=False),
                sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
                sa.Column("freshness", sa.String(16), nullable=False),
                sa.Column("data_quality", sa.String(16), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("state_payload", json_type, nullable=False),
                *_timestamps(),
            ],
            [
                sa.UniqueConstraint(
                    "instrument_id",
                    "timeframe",
                    "engine_version",
                    name="uq_structure_state_version",
                )
            ],
        ),
        (
            "structure_events",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column("engine_event_id", sa.String(36), nullable=False),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("event_type", sa.String(48), nullable=False),
                sa.Column("structure_class", sa.String(16), nullable=False),
                sa.Column("level", numeric, nullable=False),
                sa.Column("price", numeric, nullable=False),
                sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("quality", sa.Integer(), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("metadata", json_type, nullable=False),
                *_timestamps(),
            ],
            [sa.UniqueConstraint("engine_event_id", name="uq_structure_event_engine_id")],
        ),
        (
            "liquidity_levels",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column("engine_event_id", sa.String(36), nullable=False),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("source_type", sa.String(40), nullable=False),
                sa.Column("lower_bound", numeric, nullable=False),
                sa.Column("upper_bound", numeric, nullable=False),
                sa.Column("reference_price", numeric, nullable=False),
                sa.Column("strength", sa.Integer(), nullable=False),
                sa.Column("touch_count", sa.Integer(), nullable=False),
                sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("status", sa.String(24), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("metadata", json_type, nullable=False),
                *_timestamps(),
            ],
            [sa.UniqueConstraint("engine_event_id", name="uq_liquidity_level_engine_id")],
        ),
        (
            "liquidity_events",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column("engine_event_id", sa.String(36), nullable=False),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("event_type", sa.String(40), nullable=False),
                sa.Column("level_id", sa.String(36), nullable=False),
                sa.Column("level", numeric, nullable=False),
                sa.Column("extreme", numeric, nullable=False),
                sa.Column("status", sa.String(24), nullable=False),
                sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("strength", sa.Integer(), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("metadata", json_type, nullable=False),
                *_timestamps(),
            ],
            [sa.UniqueConstraint("engine_event_id", name="uq_liquidity_event_engine_id")],
        ),
        (
            "breakout_events",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column("engine_event_id", sa.String(36), nullable=False),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("state", sa.String(32), nullable=False),
                sa.Column("level_id", sa.String(36), nullable=False),
                sa.Column("level", numeric, nullable=False),
                sa.Column("close", numeric, nullable=False),
                sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("quality", sa.Integer(), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("metadata", json_type, nullable=False),
                *_timestamps(),
            ],
            [sa.UniqueConstraint("engine_event_id", name="uq_breakout_event_engine_id")],
        ),
        (
            "market_regimes",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("regime", sa.String(32), nullable=False),
                sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
                sa.Column("atr_percentile", sa.Numeric(12, 8)),
                sa.Column("directional_efficiency", sa.Numeric(12, 8)),
                sa.Column("engine_version", sa.String(24), nullable=False),
                *_timestamps(),
            ],
            [
                sa.UniqueConstraint(
                    "instrument_id",
                    "timeframe",
                    "as_of",
                    "engine_version",
                    name="uq_regime_observation",
                )
            ],
        ),
        (
            "market_state_snapshots",
            [
                sa.Column("id", sa.Uuid(), primary_key=True),
                sa.Column(
                    "instrument_id",
                    sa.Uuid(),
                    sa.ForeignKey("instruments.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column("timeframe", sa.String(8), nullable=False),
                sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
                sa.Column("engine_version", sa.String(24), nullable=False),
                sa.Column("snapshot", json_type, nullable=False),
                *_timestamps(),
            ],
            [
                sa.UniqueConstraint(
                    "instrument_id",
                    "timeframe",
                    "as_of",
                    "engine_version",
                    name="uq_market_state_snapshot",
                )
            ],
        ),
    ]
    for name, columns, constraints in tables:
        op.create_table(name, *columns, *constraints)
    indexes = [
        (
            "ix_swing_instrument_timeframe_confirmed",
            "swing_points",
            ["instrument_id", "timeframe", "confirmed_at"],
        ),
        (
            "ix_structure_state_instrument_timeframe",
            "market_structure_states",
            ["instrument_id", "timeframe"],
        ),
        (
            "ix_structure_event_instrument_timeframe_time",
            "structure_events",
            ["instrument_id", "timeframe", "confirmed_at"],
        ),
        ("ix_structure_event_type_time", "structure_events", ["event_type", "confirmed_at"]),
        (
            "ix_liquidity_level_instrument_status",
            "liquidity_levels",
            ["instrument_id", "timeframe", "status"],
        ),
        (
            "ix_liquidity_event_instrument_time",
            "liquidity_events",
            ["instrument_id", "timeframe", "confirmed_at"],
        ),
        (
            "ix_breakout_event_instrument_time",
            "breakout_events",
            ["instrument_id", "timeframe", "confirmed_at"],
        ),
        (
            "ix_regime_instrument_timeframe_asof",
            "market_regimes",
            ["instrument_id", "timeframe", "as_of"],
        ),
        (
            "ix_market_state_instrument_timeframe_asof",
            "market_state_snapshots",
            ["instrument_id", "timeframe", "as_of"],
        ),
    ]
    for name, table, columns in indexes:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for table in (
        "market_state_snapshots",
        "market_regimes",
        "breakout_events",
        "liquidity_events",
        "liquidity_levels",
        "structure_events",
        "market_structure_states",
        "swing_points",
    ):
        op.drop_table(table)
