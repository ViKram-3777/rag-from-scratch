import hashlib
import logging
import time

from sqlalchemy import delete, text

from app.chunking.config import ChunkConfig
from app.chunking.strategies import chunk_text
from app.database.session import SessionLocal
from app.embeddings.hashing import HashingEmbedder
from app.indexing.service import schedule_document_embedding
from app.ingestion.cleaning import clean_text
from app.ingestion.extractors import IngestionError, extract
from app.ingestion.metadata import build_metadata, classify
from app.models.document import Document, DocumentChunk, DocumentMetadata
from app.storage.files import get_storage
from app.retrieval.sparse import index_chunks      # add with the other imports


logger = logging.getLogger(__name__)

# Incremental re-indexing: keep the old vectors keyed by chunk text hash, then re-attach them to any
# new chunk with identical text. Runs in the same transaction as the chunk replacement.
_SNAPSHOT = text("""
    CREATE TEMP TABLE _old_emb ON COMMIT DROP AS
    SELECT c.content_hash, e.model_id, e.embedding
    FROM chunk_embeddings e JOIN document_chunks c ON c.id = e.chunk_id
    WHERE c.document_id = :doc
""")
_RESTORE = text("""
    INSERT INTO chunk_embeddings (chunk_id, kb_id, model_id, embedding)
    SELECT DISTINCT ON (nc.id, o.model_id) nc.id, nc.kb_id, o.model_id, o.embedding
    FROM document_chunks nc JOIN _old_emb o ON o.content_hash = nc.content_hash
    WHERE nc.document_id = :doc AND nc.level <> 'parent'
""")


def process_document(document_id: int) -> None:
    """Extract -> clean -> metadata -> classify -> chunk -> persist -> schedule embedding."""
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        doc.status, doc.error = "processing", None
        db.commit()
        ready = False
        try:
            stats: dict[str, float | int] = {}
            t = time.perf_counter()
            raw = get_storage().read(doc.storage_path)
            extracted = extract(doc.file_type, raw)
            stats["extract_ms"] = round((time.perf_counter() - t) * 1000, 1)

            t = time.perf_counter()
            text_ = clean_text(extracted.text, dehyphenate=doc.file_type == "pdf")
            stats["clean_ms"] = round((time.perf_counter() - t) * 1000, 1)
            if not text_:
                raise IngestionError("No extractable text (scanned PDFs need OCR, which is not supported)")

            meta = build_metadata(doc.filename, doc.file_type, doc.size_bytes, text_, extracted.metadata)
            doc.doc_class = classify(doc.file_type, text_)

            cfg = ChunkConfig(**doc.chunk_config)
            t = time.perf_counter()
            chunks = chunk_text(text_, cfg, embedder=HashingEmbedder() if cfg.strategy == "semantic" else None)
            stats["chunk_ms"] = round((time.perf_counter() - t) * 1000, 1)
            if not chunks:
                raise IngestionError("Chunking produced no chunks")

            db.execute(_SNAPSHOT, {"doc": doc.id})
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
            db.execute(delete(DocumentMetadata).where(DocumentMetadata.document_id == doc.id))
            db.add_all(DocumentMetadata(document_id=doc.id, key=k, value=v) for k, v in meta.items())

            rows = [
                DocumentChunk(document_id=doc.id, kb_id=doc.kb_id, chunk_index=i, content=c.text,
                              content_hash=hashlib.sha256(c.text.encode("utf-8")).hexdigest(),
                              start_char=c.start, end_char=c.end, level=c.level, strategy=cfg.strategy)
                for i, c in enumerate(chunks)
            ]
            db.add_all(r for r, c in zip(rows, chunks) if c.parent_index is None)
            db.flush()  # parents get ids
            children = []
            for r, c in zip(rows, chunks):
                if c.parent_index is not None:
                    r.parent_chunk_id = rows[c.parent_index].id
                    children.append(r)
            db.add_all(children)
            db.flush()
            index_chunks(db, rows)                  # NEW: build the BM25 term index
            stats["embeddings_reused"] = db.execute(_RESTORE, {"doc": doc.id}).rowcount

            stats.update(chunk_count=len(chunks), char_count=len(text_))
            doc.stats, doc.status = stats, "ready"
            db.commit()
            ready = True
        except Exception as exc:
            db.rollback()
            logger.exception("Ingestion failed for document %s", document_id)
            doc = db.get(Document, document_id)
            doc.status = "failed"
            doc.error = (str(exc) if isinstance(exc, IngestionError) else f"Processing error: {type(exc).__name__}")[:500]
            db.commit()
        if ready:
            schedule_document_embedding(db, document_id)