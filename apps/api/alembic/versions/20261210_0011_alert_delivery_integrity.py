"""Atomic alert identity, including global alerts and repeated setup transitions.

Revision ID: 20261210_0011
Revises: 20260821_0010
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC

import sqlalchemy as sa

from alembic import op

revision: str = "20261210_0011"
down_revision: str | None = "20260821_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("alert_events", sa.Column("dedup_key", sa.String(64), nullable=True))
    table = sa.table(
        "alert_events",
        sa.column("id", sa.Uuid()),
        sa.column("source_type"),
        sa.column("reference_id", sa.Uuid()),
        sa.column("alert_type"),
        sa.column("instrument"),
        sa.column("triggered_at", sa.DateTime()),
        sa.column("dedup_key"),
    )
    connection = op.get_bind()
    seen: set[str] = set()
    for row in connection.execute(sa.select(table).order_by(table.c.id)).mappings():
        timestamp = row["triggered_at"]
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        occurrence = (
            timestamp.astimezone(UTC).isoformat() if row["source_type"] == "SETUP" else None
        )
        identity = [
            row["source_type"],
            str(row["reference_id"]) if row["reference_id"] else None,
            row["alert_type"],
            (row["instrument"] or "").strip().upper() or None,
            occurrence,
        ]
        key = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
        # Preserve legacy duplicate rows and their IDs; all future retries use the canonical key.
        if key in seen:
            key = hashlib.sha256(f"legacy:{row['id']}".encode()).hexdigest()
        seen.add(key)
        connection.execute(table.update().where(table.c.id == row["id"]).values(dedup_key=key))
    with op.batch_alter_table("alert_events") as batch:
        batch.drop_constraint("uq_alert_event_dedup", type_="unique")
        batch.alter_column("dedup_key", existing_type=sa.String(64), nullable=False)
        batch.create_unique_constraint("uq_alert_event_dedup", ["dedup_key"])


def downgrade() -> None:
    # Old identity cannot represent repeated transitions. Refuse a lossy downgrade.
    table = sa.table(
        "alert_events",
        sa.column("source_type"),
        sa.column("reference_id"),
        sa.column("alert_type"),
        sa.column("instrument"),
    )
    duplicates = (
        op.get_bind()
        .execute(
            sa.select(sa.func.count())
            .select_from(table)
            .group_by(*table.c)
            .having(sa.func.count() > 1)
            .limit(1)
        )
        .first()
    )
    if duplicates:
        raise RuntimeError("Repeated alert transitions require archival before downgrade")
    with op.batch_alter_table("alert_events") as batch:
        batch.drop_constraint("uq_alert_event_dedup", type_="unique")
        batch.create_unique_constraint(
            "uq_alert_event_dedup", ["source_type", "reference_id", "alert_type", "instrument"]
        )
        batch.drop_column("dedup_key")
