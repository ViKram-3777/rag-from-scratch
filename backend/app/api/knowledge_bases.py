from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.schemas.knowledge_base import KBCreate, KBOut
from app.models.document import Document
from app.storage.files import get_storage
from app.core.config import get_settings
from app.embeddings.registry import CATALOG

router = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge-bases"])


def get_owned_kb(kb_id: int, db: Session, user: User) -> KnowledgeBase:
    """Single ownership gate. Returns 404 (not 403) so IDs of others' KBs aren't revealed."""
    kb = db.scalar(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.owner_id == user.id)
    )
    if kb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Knowledge base not found")
    return kb


@router.post("", response_model=KBOut, status_code=201)
def create_kb(body: KBCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    model_name = body.embedding_model or get_settings().default_embedding_model
    if model_name not in CATALOG:
        raise HTTPException(422, f"Unknown embedding model. Available: {', '.join(CATALOG)}")
    kb = KnowledgeBase(owner_id=user.id, name=body.name.strip(), description=body.description,
                       embedding_model=model_name)
    db.add(kb)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a knowledge base with that name")
    db.refresh(kb)
    return kb


@router.get("", response_model=list[KBOut])
def list_kbs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(
        select(KnowledgeBase).where(KnowledgeBase.owner_id == user.id).order_by(KnowledgeBase.id)
    ).all()


@router.get("/{kb_id}", response_model=KBOut)
def get_kb(kb_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_owned_kb(kb_id, db, user)


@router.delete("/{kb_id}", status_code=204)
def delete_kb(kb_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    keys = db.scalars(select(Document.storage_path).where(Document.kb_id == kb.id)).all()
    db.delete(kb)
    db.commit()
    storage = get_storage()
    for key in keys:
        if key:
            storage.delete(key)