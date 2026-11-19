"""BM25 term index: chunk_terms and document_chunks.token_len"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.add_column("document_chunks", sa.Column("token_len", sa.Integer, nullable=False, server_default="0"))
    op.create_table(
        "chunk_terms",
        sa.Column("chunk_id", sa.Integer, sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("term", sa.String(64), primary_key=True),
        sa.Column("kb_id", sa.Integer, sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tf", sa.Integer, nullable=False),
    )
    op.create_index("ix_chunk_terms_kb_term", "chunk_terms", ["kb_id", "term"])


def downgrade():
    op.drop_table("chunk_terms")
    op.drop_column("document_chunks", "token_len")