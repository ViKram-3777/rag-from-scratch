from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.retrieval.service import RetrievalError, retrieve
from app.schemas.retrieval import SearchRequest

router = APIRouter(tags=["retrieval"])


def _run(db: Session, user: User, kb_id: int, body: SearchRequest, compare: bool) -> dict:
    kb = get_owned_kb(kb_id, db, user)
    try:
        result = retrieve(db, user, kb, body, compare=compare)
    except RetrievalError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.message)
    db.commit()   # persists the lazy BM25 backfill for chunks indexed before Phase 4
    return result


@router.post("/api/knowledge-bases/{kb_id}/search")
def search(kb_id: int, body: SearchRequest, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """Dense, sparse (BM25) or hybrid (RRF) retrieval over one knowledge base."""
    return _run(db, user, kb_id, body, compare=False)


@router.post("/api/knowledge-bases/{kb_id}/search/compare")
def search_compare(kb_id: int, body: SearchRequest, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Run dense, sparse and hybrid on the same candidates and report overlap (`method` is ignored)."""
    return _run(db, user, kb_id, body, compare=True)