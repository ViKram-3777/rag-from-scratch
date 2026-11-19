"""embedding models, chunk embeddings, embedding jobs; chunk content_hash; KB embedding_model"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("knowledge_bases", sa.Column(
        "embedding_model", sa.String(64), nullable=False, server_default="bge-small-en-v1.5"))

    op.add_column("document_chunks", sa.Column("content_hash", sa.String(64)))
    op.execute("UPDATE document_chunks SET content_hash = encode(sha256(convert_to(content, 'UTF8')), 'hex')")
    op.alter_column("document_chunks", "content_hash", nullable=False)

    op.create_table(
        "embedding_models",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(64), nullable=False, unique=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("dim", sa.Integer, nullable=False),
        sa.Column("metric", sa.String(8), nullable=False, server_default="cosine"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("metric IN ('cosine','ip','l2')", name="ck_embmodel_metric"),
    )
    op.create_table(
        "chunk_embeddings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("chunk_id", sa.Integer, sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kb_id", sa.Integer, sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_id", sa.Integer, sa.ForeignKey("embedding_models.id"), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("chunk_id", "model_id", name="uq_chunkemb_chunk_model"),
    )
    op.create_index("ix_chunkemb_kb_model", "chunk_embeddings", ["kb_id", "model_id"])
    op.create_table(
        "embedding_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kb_id", sa.Integer, sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.Integer, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_id", sa.Integer, sa.ForeignKey("embedding_models.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text),
        sa.Column("chunks_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("chunks_done", sa.Integer, nullable=False, server_default="0"),
        sa.Column("chunks_new", sa.Integer, nullable=False, server_default="0"),
        sa.Column("embed_ms", sa.Float, nullable=False, server_default="0"),
        sa.Column("wall_ms", sa.Float, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('queued','running','done','failed')", name="ck_embjob_status"),
    )
    op.create_index("ix_embjob_kb", "embedding_jobs", ["kb_id"])
    op.create_index("ix_embjob_doc_model", "embedding_jobs", ["document_id", "model_id"])


def downgrade():
    op.drop_table("embedding_jobs")
    op.drop_table("chunk_embeddings")
    op.drop_table("embedding_models")
    op.drop_column("document_chunks", "content_hash")
    op.drop_column("knowledge_bases", "embedding_model")