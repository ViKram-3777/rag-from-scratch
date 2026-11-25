from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.core.deps import get_current_user
from app.database.session import get_db
from app.generation.engine import answer_question
from app.generation.history import save_history
from app.llm.base import LLMError, LLMProvider
from app.llm.registry import get_llm
from app.models.history import Citation, GeneratedAnswer, QueryHistory, RetrievalResult
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.retrieval.service import RetrievalError
from app.schemas.generation import AskRequest

router = APIRouter(tags=["generation"])


def _summary(q: QueryHistory) -> dict:
    return {"id": q.id, "kb_id": q.kb_id, "question": q.question, "mode": q.mode, "status": q.status,
            "verified": q.verified, "abstained": q.abstained, "latency_ms": q.latency_ms, "llm_calls": q.llm_calls,
            "prompt_tokens": q.prompt_tokens, "completion_tokens": q.completion_tokens,
            "estimated_cost": q.estimated_cost, "created_at": q.created_at}


@router.post("/api/knowledge-bases/{kb_id}/ask")
def ask(kb_id: int, body: AskRequest, db: Session = Depends(get_db),
        user: User = Depends(get_current_user), llm: LLMProvider = Depends(get_llm)):
    """Answer a question from a knowledge base with citations. Modes: standard, self_rag, crag."""
    kb = get_owned_kb(kb_id, db, user)
    try:
        result = answer_question(db, user, kb, body, llm)
    except LLMError as exc:
        db.rollback()
        raise HTTPException(503, f"LLM provider error: {exc}")
    except RetrievalError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.message)
    result["query_id"] = save_history(db, user, kb, body, result)
    db.commit()
    return result


@router.get("/api/knowledge-bases/{kb_id}/queries")
def list_queries(kb_id: int, limit: int = 50, offset: int = 0, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    rows = db.scalars(
        select(QueryHistory).where(QueryHistory.kb_id == kb.id, QueryHistory.user_id == user.id)
        .order_by(QueryHistory.id.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))).all()
    return [_summary(q) for q in rows]


@router.get("/api/queries/{query_id}")
def get_query(query_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.scalar(
        select(QueryHistory).join(KnowledgeBase, QueryHistory.kb_id == KnowledgeBase.id)
        .where(QueryHistory.id == query_id, QueryHistory.user_id == user.id, KnowledgeBase.owner_id == user.id))
    if q is None:
        raise HTTPException(404, "Query not found")
    ans = db.scalar(select(GeneratedAnswer).where(GeneratedAnswer.query_id == q.id))
    cites = db.scalars(select(Citation).where(Citation.answer_id == ans.id).order_by(Citation.marker)).all() if ans else []
    results = db.scalars(select(RetrievalResult).where(RetrievalResult.query_id == q.id)
                         .order_by(RetrievalResult.stage, RetrievalResult.rank)).all()
    return {**_summary(q), "config": q.config,
            "answer": ans.answer if ans else None, "provider": ans.provider if ans else None,
            "model": ans.model if ans else None,
            "support_level": ans.support_level if ans else None, "support_source": ans.support_source if ans else None,
            "regenerations": ans.regenerations if ans else 0, "trace": ans.trace if ans else [],
            "citations": [{"marker": c.marker, "document_id": c.document_id, "filename": c.filename,
                           "chunk_ids": c.chunk_ids, "start_char": c.start_char, "end_char": c.end_char,
                           "snippet": c.snippet} for c in cites],
            "retrieval_results": [{"stage": r.stage, "rank": r.rank, "chunk_id": r.chunk_id,
                                   "document_id": r.document_id, "score": r.score} for r in results]}