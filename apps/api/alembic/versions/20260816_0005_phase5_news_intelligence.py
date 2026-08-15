"""Phase 5 news intelligence persistence.

Revision ID: 20260816_0005
Revises: 20260815_0004
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260816_0005"
down_revision: str | None = "20260815_0004"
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
        "news_articles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider_article_id", sa.String(160), nullable=False),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("source_tier", sa.String(20), nullable=False),
        sa.Column("source_reference", sa.String(1024), nullable=False),
        sa.Column("canonical_source_reference", sa.String(1024), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("normalized_title", sa.String(500), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("content_text", sa.Text()),
        sa.Column("content_fingerprint", sa.String(64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("category", sa.String(48), nullable=False),
        sa.Column("sentiment", sa.String(16), nullable=False),
        sa.Column("materiality", sa.String(16), nullable=False),
        sa.Column("evidence_quality", sa.String(16), nullable=False),
        sa.Column("importance", sa.Integer(), nullable=False),
        sa.Column("classification", sa.JSON(), nullable=False),
        sa.Column("reaction_payload", sa.JSON(), nullable=False),
        sa.Column("market_reaction_confirmed", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(24), nullable=False),
        sa.Column("freshness", sa.String(16), nullable=False),
        sa.Column("quality", sa.String(16), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("provider_article_id", "source", name="uq_news_article_provider"),
    )
    op.create_index(
        "ix_news_article_published_importance", "news_articles", ["published_at", "importance"]
    )
    op.create_index(
        "ix_news_article_category_materiality", "news_articles", ["category", "materiality"]
    )
    op.create_index("ix_news_article_fingerprint", "news_articles", ["content_fingerprint"])
    op.create_index(
        "ix_news_article_canonical_reference", "news_articles", ["canonical_source_reference"]
    )

    op.create_table(
        "news_entities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Uuid(),
            sa.ForeignKey("news_articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(24), nullable=False),
        sa.Column("value", sa.String(200), nullable=False),
        sa.Column("normalized_value", sa.String(200), nullable=False),
        sa.Column("extraction_method", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "article_id", "entity_type", "normalized_value", name="uq_news_entity_article"
        ),
    )
    op.create_index(
        "ix_news_entity_normalized", "news_entities", ["entity_type", "normalized_value"]
    )

    op.create_table(
        "news_asset_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Uuid(),
            sa.ForeignKey("news_articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("link_type", sa.String(24), nullable=False),
        sa.Column("value", sa.String(80), nullable=False),
        sa.Column("mapping_method", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("article_id", "link_type", "value", name="uq_news_asset_link"),
    )
    op.create_index("ix_news_asset_link_value", "news_asset_links", ["link_type", "value"])

    op.create_table(
        "alerts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "article_id",
            sa.Uuid(),
            sa.ForeignKey("news_articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alert_type", sa.String(48), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("instrument", sa.String(64)),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("message", sa.String(1000), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "article_id", "alert_type", "instrument", name="uq_alert_article_type_instrument"
        ),
    )
    op.create_index("ix_alert_status_triggered", "alerts", ["status", "triggered_at"])
    op.create_index("ix_alert_instrument_triggered", "alerts", ["instrument", "triggered_at"])


def downgrade() -> None:
    for table in ("alerts", "news_asset_links", "news_entities", "news_articles"):
        op.drop_table(table)
