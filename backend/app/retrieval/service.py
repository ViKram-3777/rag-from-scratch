import time

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.embeddings.registry import CATALOG, get_embedder
from app.models.document import DocumentChunk
from app.models.indexing import EmbeddingModel
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.retrieval.dense import run_dense, similarity
from app.retrieval.filters import build_document_filter
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.sparse import bm25_search, ensure_sparse_index
from app.retrieval.tokenizer import tokenize
from app.schemas.retrieval import SearchRequest


class RetrievalError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


def _ms(t: float) -> float:
    return round((time.perf_counter() - t) * 1000, 2)


def _hit(r) -> dict:
    return {"chunk_id": r["chunk_id"], "document_id": r["document_id"], "filename": r["filename"],
            "file_type": r["file_type"], "chunk_index": r["chunk_index"], "level": r["level"],
            "content": r["content"], "start_char": r["start_char"], "end_char": r["end_char"],
            "scores": {}, "ranks": {}, "matched_terms": []}


def _resolve_model(db: Session, kb: KnowledgeBase, requested: str | None):
    name = requested or kb.embedding_model
    if name not in CATALOG:
        raise RetrievalError(422, f"Unknown embedding model '{name}'. Available: {', '.join(CATALOG)}")
    model = db.scalar(select(EmbeddingModel).where(EmbeddingModel.name == name))
    n_vec = 0
    if model is not None:
        n_vec = db.scalar(text("SELECT COUNT(*) FROM chunk_embeddings WHERE kb_id = :kb AND model_id = :m"),
                          {"kb": kb.id, "m": model.id})
    if not n_vec:
        raise RetrievalError(
            409, f"No vectors for model '{name}' in this knowledge base yet. Index it with "
                 f"POST /api/knowledge-bases/{kb.id}/embed, or wait for the embedding job to finish.")
    return model, n_vec


def _dense_stage(db, user, kb, model, n_vec, qvec, req, fsql, fparams, trace) -> list[dict]:
    n_chunks = db.scalar(select(func.count()).select_from(DocumentChunk)
                         .where(DocumentChunk.kb_id == kb.id, DocumentChunk.level != "parent"))
    mode = req.search_mode
    if mode == "auto":
        mode = "exact" if n_vec <= get_settings().exact_scan_threshold else "ann"
    t = time.perf_counter()
    rows, notes, plan = run_dense(db, model=model, kb_id=kb.id, user_id=user.id, qvec=qvec,
                                  limit=req.candidate_k, filter_sql=fsql, filter_params=fparams,
                                  mode=mode, explain=req.explain)
    stage = {"stage": "dense_retrieval", "ms": _ms(t), "metric": model.metric,
             "vectors_in_scope": n_vec, "candidates": len(rows), **notes}
    if n_vec < n_chunks:
        stage["warning"] = f"Indexing incomplete for this model: {n_vec}/{n_chunks} chunks embedded"
    if mode == "ann" and fsql is None and len(rows) < min(req.candidate_k, n_vec):
        stage["warning"] = ("ANN returned fewer candidates than exist. The HNSW index is shared across "
                            "knowledge bases, so filtering by KB can under-return. Use search_mode=exact.")
    if plan:
        stage["plan"] = plan
    trace.append(stage)
    hits = []
    for i, r in enumerate(rows, start=1):
        h = _hit(r)
        h["scores"]["dense"] = round(similarity(model.metric, float(r["distance"])), 6)
        h["ranks"]["dense"] = i
        hits.append(h)
    return hits


def _sparse_stage(db, user, kb, req, fsql, fparams, trace) -> list[dict]:
    s = get_settings()
    terms = sorted(set(tokenize(req.query)))
    stage = {"stage": "sparse_retrieval", "terms": terms, "k1": s.bm25_k1, "b": s.bm25_b}
    if not terms:
        trace.append({**stage, "ms": 0, "candidates": 0,
                      "note": "query has no searchable terms after stopword removal"})
        return []
    t = time.perf_counter()
    backfilled = ensure_sparse_index(db, kb.id)
    rows = bm25_search(db, kb_id=kb.id, user_id=user.id, terms=terms, limit=req.candidate_k,
                       k1=s.bm25_k1, b=s.bm25_b, filter_sql=fsql, filter_params=fparams)
    trace.append({**stage, "ms": _ms(t), "candidates": len(rows), "backfilled_chunks": backfilled})
    hits = []
    for i, r in enumerate(rows, start=1):
        h = _hit(r)
        h["scores"]["bm25"] = round(float(r["score"]), 6)
        h["ranks"]["sparse"] = i
        h["matched_terms"] = list(r["matched"])
        hits.append(h)
    return hits


def _merge(*lists: list[dict]) -> dict[int, dict]:
    by_id: dict[int, dict] = {}
    for lst in lists:
        for h in lst:
            cur = by_id.setdefault(h["chunk_id"], {**h, "scores": {}, "ranks": {}, "matched_terms": []})
            cur["scores"].update(h["scores"])
            cur["ranks"].update(h["ranks"])
            if h["matched_terms"]:
                cur["matched_terms"] = h["matched_terms"]
    return by_id


def _ranked(hits: list[dict], top_k: int) -> list[dict]:
    return [{**h, "rank": i} for i, h in enumerate(hits[:top_k], start=1)]


def retrieve(db: Session, user: User, kb: KnowledgeBase, req: SearchRequest, compare: bool = False,
             dense_override: str | None = None) -> dict:
    trace: list[dict] = []
    want_dense = compare or req.method in ("dense", "hybrid")
    want_sparse = compare or req.method in ("sparse", "hybrid")
    fsql, fparams = build_document_filter(req.filters, kb.id)
    dense: list[dict] = []
    sparse: list[dict] = []
    model_name = None

    if want_dense:
        model, n_vec = _resolve_model(db, kb, req.model)
        model_name = model.name
        t = time.perf_counter()
        embedder = get_embedder(model.name)
        if dense_override is not None:   # HyDE: embed the generated passage as a document, not as a query
            qvec = embedder.embed([dense_override])[0]
        else:
            qvec = embedder.embed_query(req.query)
        trace.append({"stage": "query_embedding", "ms": _ms(t), "model": model.name, "dim": model.dim,
                      "input": "hypothetical_document" if dense_override is not None else "query"})
        dense = _dense_stage(db, user, kb, model, n_vec, qvec, req, fsql, fparams, trace)
    if want_sparse:
        sparse = _sparse_stage(db, user, kb, req, fsql, fparams, trace)

    hybrid: list[dict] = []
    if compare or req.method == "hybrid":
        t = time.perf_counter()
        fused = reciprocal_rank_fusion(
            {"dense": [h["chunk_id"] for h in dense], "sparse": [h["chunk_id"] for h in sparse]},
            k=req.rrf_k, weights={"dense": req.dense_weight, "sparse": req.sparse_weight})
        by_id = _merge(dense, sparse)
        for f in fused[: req.top_k]:
            h = by_id[f.chunk_id]
            h["scores"]["rrf"] = round(f.score, 6)
            h["ranks"] = f.ranks
            hybrid.append(h)
        trace.append({"stage": "fusion", "ms": _ms(t), "method": "reciprocal_rank_fusion", "rrf_k": req.rrf_k,
                      "weights": {"dense": req.dense_weight, "sparse": req.sparse_weight},
                      "fused_candidates": len(fused)})

    if not compare:
        hits = {"dense": dense, "sparse": sparse, "hybrid": hybrid}[req.method]
        return {"query": req.query, "method": req.method, "model": model_name,
                "hits": _ranked(hits, req.top_k), "trace": trace}

    top = lambda lst: {h["chunk_id"] for h in lst[: req.top_k]}  # noqa: E731
    d, s, hy = top(dense), top(sparse), top(hybrid)
    union = d | s
    return {
        "query": req.query, "model": model_name,
        "results": {"dense": _ranked(dense, req.top_k), "sparse": _ranked(sparse, req.top_k),
                    "hybrid": _ranked(hybrid, req.top_k)},
        "overlap": {"dense_sparse_jaccard": round(len(d & s) / len(union), 3) if union else None,
                    "hybrid_from_both": len(hy & d & s), "hybrid_dense_only": len((hy & d) - s),
                    "hybrid_sparse_only": len((hy & s) - d)},
        "trace": trace,
    }