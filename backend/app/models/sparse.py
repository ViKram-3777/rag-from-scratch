from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ChunkTerm(Base):
    """BM25 term index: one row per (chunk, term) with the term frequency."""
    __tablename__ = "chunk_terms"
    __table_args__ = (Index("ix_chunk_terms_kb_term", "kb_id", "term"),)

    chunk_id: Mapped[int] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True)
    term: Mapped[str] = mapped_column(String(64), primary_key=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"))
    tf: Mapped[int] = mapped_column(Integer)