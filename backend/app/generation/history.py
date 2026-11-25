from sqlalchemy.orm import Session

from app.models.history import Citation, GeneratedAnswer, QueryHistory, RetrievalResult
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.schemas.generation import AskRequest

_SCORE_ORDER = ("rerank", "rrf_active", "rrf_multi", "rrf", "bm25", "dense")


def _score(scores: dict) -> float | None:
    for key in _SCORE_ORDER:
        if key in scores:
            return float(scores[key])
    return None


def _stored_trace(result: dict) -> list[dict]:
    """The answer trace, with the retrieval sub-stages (embedding, dense, BM25, fusion, rerank, ...) nested
    under the "retrieval" span as "stages", so the Pipeline Visualizer can replay a saved run."""
    sub = (result.get("retrieval") or {}).get("trace") or []
    out, nested = [], False
    for span in result["trace"]:
        if span.get("stage") == "retrieval" and sub and not nested:
            span, nested = {**span, "stages": sub}, True
        out.append(span)
    return out


def save_history(db: Session, user: User, kb: KnowledgeBase, req: AskRequest, result: dict) -> int:
    u = result["usage"]
    q = QueryHistory(
        user_id=user.id, kb_id=kb.id, question=req.query, mode=result["mode"], status=result["status"],
        verified=result["verified"], abstained=result["abstained"], config=req.model_dump(mode="json"),
        latency_ms=result["latency_ms"], llm_calls=u["llm_calls"], prompt_tokens=u["prompt_tokens"],
        completion_tokens=u["completion_tokens"], estimated_cost=u["estimated_cost_usd"])
    db.add(q)
    db.flush()
    for h in (result.get("retrieval") or {}).get("hits", []):
        db.add(RetrievalResult(query_id=q.id, stage="retrieved", rank=h["rank"], chunk_id=h["chunk_id"],
                               document_id=h["document_id"], score=_score(h["scores"])))
    for b in ((result.get("context") or {}).get("blocks") or []):
        db.add(RetrievalResult(query_id=q.id, stage="context", rank=b["marker"],
                               chunk_id=(b["chunk_ids"] or [None])[0], document_id=b["document_id"]))
    support = (result.get("verification") or {}).get("support")
    ans = GeneratedAnswer(
        query_id=q.id, answer=result["answer"], provider=u["provider"], model=u["model"],
        support_level=support["level"] if support else None, support_source=support["source"] if support else None,
        regenerations=(result.get("verification") or {}).get("regenerations", 0), trace=_stored_trace(result))
    db.add(ans)
    db.flush()
    for c in result["citations"]:
        db.add(Citation(answer_id=ans.id, marker=c["marker"], document_id=c["document_id"], filename=c["filename"][:255],
                        chunk_ids=c["chunk_ids"], start_char=c["start_char"], end_char=c["end_char"],
                        snippet=c["snippet"]))
    return q.id