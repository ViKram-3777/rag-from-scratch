import logging
from datetime import datetime, timezone

from sqlalchemy import exists, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.embeddings.registry import CATALOG
from app.models.document import Document, DocumentChunk
from app.models.indexing import ChunkEmbedding, EmbeddingJob, EmbeddingModel
from app.models.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)
ACTIVE = ("queued", "running")
_OPCLASS = {"cosine": "vector_cosine_ops", "ip": "vector_ip_ops", "l2": "vector_l2_ops"}


def index_name(model_id: int) -> str:
    return f"ix_chunk_emb_hnsw_m{int(model_id)}"


def _ensure_index(db: Session, m: EmbeddingModel) -> None:
    s = get_settings()
    # Only ints and a fixed opclass map are interpolated; nothing user-supplied reaches the DDL.
    db.execute(text(
        f"CREATE INDEX IF NOT EXISTS {index_name(m.id)} ON chunk_embeddings "
        f"USING hnsw ((embedding::vector({int(m.dim)})) {_OPCLASS[m.metric]}) "
        f"WITH (m = {int(s.hnsw_m)}, ef_construction = {int(s.hnsw_ef_construction)}) "
        f"WHERE model_id = {int(m.id)}"
    ))


def ensure_model(db: Session, name: str) -> EmbeddingModel:
    """Get or register a catalog model (and its per-model HNSW index). Raises ValueError if unknown."""
    spec = CATALOG.get(name)
    if spec is None:
        raise ValueError(f"Unknown embedding model '{name}'. Available: {', '.join(CATALOG)}")
    row = db.scalar(select(EmbeddingModel).where(EmbeddingModel.name == name))
    if row is None:
        row = EmbeddingModel(name=spec.name, provider=spec.provider, dim=spec.dim, metric=spec.metric)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:  # another process registered it first
            row = db.scalar(select(EmbeddingModel).where(EmbeddingModel.name == name))
    _ensure_index(db, row)
    return row


def pending_stmt(doc_id: int, model_id: int):
    """Embeddable chunks (not parents) of a document that have no vector for this model yet."""
    return (
        select(DocumentChunk.id, DocumentChunk.content)
        .where(DocumentChunk.document_id == doc_id, DocumentChunk.level != "parent",
               ~exists().where(ChunkEmbedding.chunk_id == DocumentChunk.id, ChunkEmbedding.model_id == model_id))
        .order_by(DocumentChunk.chunk_index)
    )


def missing_count(db: Session, doc_id: int, model_id: int) -> int:
    return len(db.execute(pending_stmt(doc_id, model_id)).all())


def create_job(db: Session, doc: Document, model: EmbeddingModel,
               skip_if_complete: bool = False) -> tuple[EmbeddingJob | None, bool]:
    """Returns (job, created). An already-active job for the same document+model is reused."""
    active = db.scalar(select(EmbeddingJob).where(
        EmbeddingJob.document_id == doc.id, EmbeddingJob.model_id == model.id, EmbeddingJob.status.in_(ACTIVE)))
    if active:
        return active, False
    if skip_if_complete and missing_count(db, doc.id, model.id) == 0:
        return None, False
    job = EmbeddingJob(kb_id=doc.kb_id, document_id=doc.id, model_id=model.id, status="queued")
    db.add(job)
    db.flush()
    return job, True


def schedule(job_id: int) -> None:
    """Hand a committed job to the queue (or run it inline in tests)."""
    s = get_settings()
    try:
        if s.job_backend == "inline":
            from app.indexing.jobs import run_embedding_job
            run_embedding_job(job_id)
        else:
            from redis import Redis
            from rq import Queue
            Queue("embeddings", connection=Redis.from_url(s.redis_url)).enqueue(
                "app.indexing.jobs.run_embedding_job", job_id, job_timeout=3600)
    except Exception as exc:
        logger.exception("Could not schedule embedding job %s", job_id)
        with SessionLocal() as db:
            job = db.get(EmbeddingJob, job_id)
            if job is not None and job.status == "queued":
                job.status, job.error = "failed", f"Could not enqueue job: {type(exc).__name__}"
                job.finished_at = datetime.now(timezone.utc)
                db.commit()


def schedule_document_embedding(db: Session, document_id: int) -> None:
    """Called after a document is chunked: embed it with its knowledge base's model."""
    try:
        doc = db.get(Document, document_id)
        kb = db.get(KnowledgeBase, doc.kb_id)
        model = ensure_model(db, kb.embedding_model)
        job, created = create_job(db, doc, model)
        db.commit()
        if created:
            schedule(job.id)
    except Exception:
        db.rollback()
        logger.exception("Could not schedule embedding for document %s", document_id)