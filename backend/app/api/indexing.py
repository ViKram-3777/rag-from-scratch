import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.core.deps import get_current_user
from app.database.session import get_db
from app.embeddings.registry import CATALOG, get_embedder
from app.indexing.service import create_job, ensure_model, index_name, schedule
from app.models.document import Document
from app.models.indexing import EmbeddingJob, EmbeddingModel
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.schemas.indexing import BenchmarkRequest, EmbedRequest, JobOut, ModelInfo

router = APIRouter(tags=["indexing"])


def _job_out(job: EmbeddingJob, model_name: str) -> JobOut:
    return JobOut.model_validate(job).model_copy(update={"model": model_name})


def _owned_job(job_id: int, db: Session, user: User) -> tuple[EmbeddingJob, str]:
    row = db.execute(
        select(EmbeddingJob, EmbeddingModel.name)
        .join(KnowledgeBase, EmbeddingJob.kb_id == KnowledgeBase.id)
        .join(EmbeddingModel, EmbeddingJob.model_id == EmbeddingModel.id)
        .where(EmbeddingJob.id == job_id, KnowledgeBase.owner_id == user.id)
    ).first()
    if row is None:
        raise HTTPException(404, "Embedding job not found")
    return row[0], row[1]


@router.get("/api/embedding-models", response_model=list[ModelInfo])
def list_models(user: User = Depends(get_current_user)):
    return [ModelInfo(name=s.name, provider=s.provider, dim=s.dim, metric=s.metric,
                      hf_id=s.hf_id, description=s.description) for s in CATALOG.values()]


@router.post("/api/knowledge-bases/{kb_id}/embed", response_model=list[JobOut], status_code=202)
def embed_knowledge_base(kb_id: int, body: EmbedRequest, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    """Index every ready document with an additional model (for comparing embedding models)."""
    kb = get_owned_kb(kb_id, db, user)
    try:
        model = ensure_model(db, body.model)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    docs = db.scalars(select(Document).where(Document.kb_id == kb.id, Document.status == "ready")
                      .order_by(Document.id)).all()
    created = []
    for d in docs:
        job, was_created = create_job(db, d, model, skip_if_complete=True)
        if was_created:
            created.append(job)
    db.commit()
    for job in created:
        schedule(job.id)
    ids = [j.id for j in created]
    out = []
    for jid in ids:
        job, name = _owned_job(jid, db, user)
        db.refresh(job)
        out.append(_job_out(job, name))
    return out


@router.get("/api/knowledge-bases/{kb_id}/embedding-jobs", response_model=list[JobOut])
def list_jobs(kb_id: int, document_id: int | None = None, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    stmt = (select(EmbeddingJob, EmbeddingModel.name)
            .join(EmbeddingModel, EmbeddingJob.model_id == EmbeddingModel.id)
            .where(EmbeddingJob.kb_id == kb.id).order_by(EmbeddingJob.id))
    if document_id is not None:
        stmt = stmt.where(EmbeddingJob.document_id == document_id)
    return [_job_out(j, n) for j, n in db.execute(stmt).all()]


@router.get("/api/embedding-jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job, name = _owned_job(job_id, db, user)
    return _job_out(job, name)


@router.post("/api/embedding-jobs/{job_id}/retry", response_model=JobOut, status_code=202)
def retry_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job, name = _owned_job(job_id, db, user)
    if job.status != "failed":
        raise HTTPException(409, "Only failed jobs can be retried")
    job.status, job.error = "queued", None
    db.commit()
    schedule(job.id)
    db.refresh(job)
    return _job_out(job, name)


@router.get("/api/knowledge-bases/{kb_id}/index-stats")
def index_stats(kb_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Per-model vector count, storage, embedding time and index size for a knowledge base."""
    kb = get_owned_kb(kb_id, db, user)
    models = db.execute(text("""
        SELECT m.id, m.name, m.provider, m.dim, m.metric, COUNT(e.id) AS embedded_chunks,
               COALESCE(SUM(pg_column_size(e.embedding)), 0) AS vector_bytes
        FROM embedding_models m JOIN chunk_embeddings e ON e.model_id = m.id
        WHERE e.kb_id = :kb GROUP BY m.id ORDER BY m.id"""), {"kb": kb.id}).mappings().all()
    jobs = {r["model_id"]: r for r in db.execute(text("""
        SELECT model_id, COALESCE(SUM(embed_ms), 0) AS embed_ms, COALESCE(SUM(chunks_new), 0) AS new_chunks
        FROM embedding_jobs WHERE kb_id = :kb GROUP BY model_id"""), {"kb": kb.id}).mappings().all()}
    out = []
    for m in models:
        j = jobs.get(m["id"])
        new = int(j["new_chunks"]) if j else 0
        ms = float(j["embed_ms"]) if j else 0.0
        out.append({
            "model": m["name"], "provider": m["provider"], "dim": m["dim"], "metric": m["metric"],
            "embedded_chunks": m["embedded_chunks"], "vector_bytes": int(m["vector_bytes"]),
            "embed_ms_total": round(ms, 1), "vectors_computed": new,
            "ms_per_vector": round(ms / new, 3) if new else None,
            # the HNSW index is per model across all knowledge bases, not per KB
            "index_bytes_all_kbs": db.scalar(text("SELECT pg_relation_size(to_regclass(:n))"),
                                             {"n": index_name(m["id"])}),
        })
    return {"knowledge_base_id": kb.id, "default_model": kb.embedding_model, "models": out}


@router.post("/api/embeddings/benchmark")
def benchmark(body: BenchmarkRequest, user: User = Depends(get_current_user)):
    """Compare embedding dimensions and latency. Runs in this API process, so the first call to a
    model includes download/load time (reported separately as warmup_ms)."""
    if any(len(t) > 2000 for t in body.texts):
        raise HTTPException(422, "Each text must be at most 2000 characters")
    results = []
    for name in body.models:
        try:
            embedder = get_embedder(name)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        t = time.perf_counter()
        embedder.embed(body.texts[:1])
        warmup_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        embedder.embed(body.texts)
        ms = (time.perf_counter() - t) * 1000
        results.append({
            "model": name, "dim": embedder.dim, "warmup_ms": round(warmup_ms, 1),
            "embed_ms": round(ms, 1), "ms_per_text": round(ms / len(body.texts), 3),
            "pgvector_bytes_per_vector": 4 * embedder.dim + 8,
        })
    return {"text_count": len(body.texts), "results": results}