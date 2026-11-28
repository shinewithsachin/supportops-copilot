"""Initial schema: tenants, users, knowledge base, conversations, orders, refunds, tickets.

The embedding column uses pgvector (`vector(768)` + HNSW index) when the extension is
available, and falls back to `real[]` with an exact dot-product scan otherwise, so the app
also runs on a stock Windows Postgres. Force a backend with VECTOR_BACKEND=pgvector|array.

Revision ID: 0001
Revises:
Create Date: 2026-11-25
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))


def _uuid_pk() -> sa.Column:
    return sa.Column("id", pg.UUID(as_uuid=True), primary_key=True)


def _ts(name: str, nullable: bool = False, default: bool = True) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if default else None,
        nullable=nullable,
    )


def _tenant_fk() -> sa.Column:
    return sa.Column(
        "tenant_id",
        pg.UUID(as_uuid=True),
        sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


def _vector_backend() -> str:
    forced = os.getenv("VECTOR_BACKEND", "auto").lower()
    if forced in {"pgvector", "array"}:
        return forced
    available = op.get_bind().execute(
        sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
    ).scalar()
    return "pgvector" if available else "array"


def upgrade() -> None:
    op.create_table(
        "tenants",
        _uuid_pk(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("widget_key", sa.String(64), nullable=False, unique=True),
        sa.Column("settings", pg.JSONB, nullable=False, server_default="{}"),
        _ts("created_at"),
    )
    op.create_table(
        "users",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="agent"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        _ts("created_at"),
    )
    op.create_table(
        "documents",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source", sa.String(40), nullable=False, server_default="text"),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("embedding_model", sa.String(80), nullable=False),
        _ts("created_at"),
    )
    op.create_table(
        "document_chunks",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column(
            "document_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        _ts("created_at"),
    )
    # Full-text search column for the keyword half of hybrid retrieval.
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN search tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', content)) STORED"
    )
    op.create_index(
        "ix_document_chunks_search", "document_chunks", ["search"], postgresql_using="gin"
    )

    if _vector_backend() == "pgvector":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        op.execute(f"ALTER TABLE document_chunks ADD COLUMN embedding vector({EMBEDDING_DIM})")
        op.execute(
            "CREATE INDEX ix_document_chunks_embedding ON document_chunks "
            "USING hnsw (embedding vector_cosine_ops)"
        )
    else:
        op.execute("ALTER TABLE document_chunks ADD COLUMN embedding real[]")
    # Dot product helper used by the array fallback (embeddings are unit-normalised).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION supportops_dot(a real[], b real[]) RETURNS double precision
        LANGUAGE sql IMMUTABLE PARALLEL SAFE AS
        $$ SELECT sum(x * y) FROM unnest(a, b) AS t(x, y) $$
        """
    )

    op.create_table(
        "conversations",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("channel", sa.String(20), nullable=False, server_default="widget"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("customer_name", sa.String(120)),
        sa.Column("customer_contact", sa.String(160)),
        sa.Column("access_token", sa.String(64), nullable=False),
        _ts("started_at"),
        _ts("last_message_at"),
    )
    op.create_index(
        "ix_conversations_tenant_last", "conversations", ["tenant_id", "last_message_at"]
    )
    op.create_table(
        "messages",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column(
            "conversation_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("tools_used", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("sources", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("run_id", pg.UUID(as_uuid=True)),
        sa.Column("model", sa.String(80)),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("guardrail_flag", sa.String(40)),
        sa.Column("feedback_score", sa.Integer),
        sa.Column("feedback_comment", sa.Text),
        _ts("created_at"),
    )
    op.create_table(
        "orders",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column("order_number", sa.String(40), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("customer_phone", sa.String(20), nullable=False),
        sa.Column("customer_email", sa.String(255)),
        sa.Column("items", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("total_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="paid"),
        sa.Column("payment_method", sa.String(20)),
        sa.Column("carrier", sa.String(60)),
        sa.Column("tracking_number", sa.String(60)),
        sa.Column("tracking_url", sa.String(300)),
        _ts("placed_at", default=False),
        _ts("shipped_at", nullable=True, default=False),
        _ts("delivered_at", nullable=True, default=False),
        sa.UniqueConstraint("tenant_id", "order_number"),
    )
    op.create_table(
        "refund_requests",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column(
            "order_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "conversation_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
        ),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("video_confirmed", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("requested_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("approved_amount", sa.Numeric(10, 2)),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("policy_check", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("decision_note", sa.Text),
        sa.Column(
            "decided_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
        _ts("decided_at", nullable=True, default=False),
        _ts("created_at"),
    )
    op.create_table(
        "tickets",
        _uuid_pk(),
        _tenant_fk(),
        sa.Column(
            "conversation_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
        ),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        _ts("created_at"),
        _ts("updated_at"),
    )


def downgrade() -> None:
    for table in (
        "tickets",
        "refund_requests",
        "orders",
        "messages",
        "conversations",
        "document_chunks",
        "documents",
        "users",
        "tenants",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS supportops_dot(real[], real[])")
