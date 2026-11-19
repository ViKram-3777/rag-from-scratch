import logging
import time
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.embeddings.registry import get_embedder
from app.indexing.service import pending_stmt
from app.models.document import DocumentChunk
from app.models.indexing import ChunkEmbedding, EmbeddingJob, EmbeddingModel

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _embed_with_retry(embedder, texts: list[str], attempts: int, base_delay: float):
    for attempt in range(1, attempts + 1):
        try:
            return embedder.embed(texts)
        except Exception:
            if attempt == attempts:
                raise
            logger.warning("Embedding batch failed (attempt %s/%s), retrying", attempt, attempts)
            time.sleep(base_delay * 2 ** (attempt - 1))


def run_embedding_job(job_id: int) -> None:
    """Embed every chunk of the job's document that lacks a vector for the job's model.

    Progress is committed per batch, so a failed job keeps what it finished and a retry resumes.
    """
    s = get_settings()
    with SessionLocal() as db:
        job = db.get(EmbeddingJob, job_id)
        if job is None or job.status == "done":
            return
        job.status, job.error = "running", None
        job.attempts += 1
        job.started_at = _now()
        db.commit()
        wall_start = time.perf_counter()
        try:
            model = db.get(EmbeddingModel, job.model_id)
            embedder = get_embedder(model.name)
            pending = db.execute(pending_stmt(job.document_id, job.model_id)).all()
            total = db.scalar(select(func.count()).select_from(DocumentChunk).where(
                DocumentChunk.document_id == job.document_id, DocumentChunk.level != "parent"))
            job.chunks_total = total
            job.chunks_done = total - len(pending)
            db.commit()

            insert = pg_insert(ChunkEmbedding).on_conflict_do_nothing(index_elements=["chunk_id", "model_id"])
            for i in range(0, len(pending), s.embedding_batch_size):
                batch = pending[i : i + s.embedding_batch_size]
                t = time.perf_counter()
                vecs = _embed_with_retry(embedder, [r.content for r in batch],
                                         s.embedding_retry_attempts, s.embedding_retry_base_delay)
                embed_ms = (time.perf_counter() - t) * 1000
                if vecs.shape != (len(batch), model.dim):
                    raise ValueError(f"Embedder returned shape {vecs.shape}, expected ({len(batch)}, {model.dim})")
                db.execute(insert, [
                    {"chunk_id": r.id, "kb_id": job.kb_id, "model_id": model.id, "embedding": v}
                    for r, v in zip(batch, vecs)
                ])
                job.chunks_done += len(batch)
                job.chunks_new += len(batch)
                job.embed_ms += embed_ms
                db.commit()

            job.status, job.finished_at = "done", _now()
            job.wall_ms += (time.perf_counter() - wall_start) * 1000
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Embedding job %s failed", job_id)
            job = db.get(EmbeddingJob, job_id)
            if job is not None:  # the document may have been deleted meanwhile
                job.status, job.finished_at = "failed", _now()
                job.error = f"{type(exc).__name__}: {exc}"[:500]
                job.wall_ms += (time.perf_counter() - wall_start) * 1000
                db.commit()