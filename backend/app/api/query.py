from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.core.deps import get_current_user
from app.database.session import get_db
from app.llm.base import LLMError, LLMProvider
from app.llm.registry import get_llm
from app.models.user import User
from app.query_translation import techniques as T
from app.query_translation.pipeline import advanced_search
from app.query_translation.self_query import load_schema, self_query
from app.reranking.registry import CATALOG as RERANKERS
from app.retrieval.service import RetrievalError
from app.schemas.query import AdvancedSearchRequest, SelfQueryRequest, TranslateRequest

router = APIRouter(tags=["query"])


@router.post("/api/query/translate")
def translate(body: TranslateRequest, user: User = Depends(get_current_user),
              llm: LLMProvider = Depends(get_llm)):
    """Run query-translation techniques and show every transformed query (no retrieval)."""
    steps = []
    try:
        for name in body.techniques:
            steps.append(T.TECHNIQUES[name](llm, body.query, body.n))
    except LLMError as exc:
        raise HTTPException(503, f"LLM provider error: {exc}")
    return {"query": body.query, "steps": [s.to_dict() for s in steps], "usage": T.usage(steps)}


@router.post("/api/knowledge-bases/{kb_id}/query/self-query")
def self_query_endpoint(kb_id: int, body: SelfQueryRequest, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user), llm: LLMProvider = Depends(get_llm)):
    """Split a request into search text + validated metadata filters for this knowledge base."""
    kb = get_owned_kb(kb_id, db, user)
    schema = load_schema(db, kb.id)
    try:
        res = self_query(llm, body.query, schema)
    except LLMError as exc:
        raise HTTPException(503, f"LLM provider error: {exc}")
    return {"query": res.query,
            "filters": res.filter.model_dump(mode="json", exclude_none=True) if res.filter else {},
            "warnings": res.warnings, "schema": schema, "step": res.step.to_dict()}


@router.get("/api/rerank-models")
def list_rerankers(user: User = Depends(get_current_user)):
    return [{"name": s.name, "provider": s.provider, "hf_id": s.hf_id, "description": s.description}
            for s in RERANKERS.values()]


@router.post("/api/knowledge-bases/{kb_id}/search/advanced")
def search_advanced(kb_id: int, body: AdvancedSearchRequest, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user), llm: LLMProvider = Depends(get_llm)):
    """Retrieval with query translation, reranking, contextual blocks and active (iterative) retrieval."""
    kb = get_owned_kb(kb_id, db, user)
    try:
        result = advanced_search(db, user, kb, body, llm)
    except RetrievalError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.message)
    db.commit()
    return result