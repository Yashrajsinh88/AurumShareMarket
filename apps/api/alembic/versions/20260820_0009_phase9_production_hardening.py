"""Phase 9 production audit hardening.

Revision ID: 20260820_0009
Revises: 20260819_0008
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260820_0009"
down_revision: str | None = "20260819_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.add_column(sa.Column("request_id", sa.String(128), nullable=True))
        batch.add_column(
            sa.Column("outcome", sa.String(16), server_default="SUCCESS", nullable=False)
        )
        batch.create_index("ix_audit_logs_request_id", ["request_id"])
        batch.create_index("ix_audit_logs_created_at", ["created_at"])
        batch.create_index("ix_audit_logs_action_outcome", ["action", "outcome"])


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_index("ix_audit_logs_action_outcome")
        batch.drop_index("ix_audit_logs_created_at")
        batch.drop_index("ix_audit_logs_request_id")
        batch.drop_column("outcome")
        batch.drop_column("request_id")
