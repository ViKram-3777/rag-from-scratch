import hashlib
import json
import time
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.chunking.config import ChunkConfig
from app.chunking.strategies import chunk_text
from app.core.config import get_settings
from app.core.deps import get_current_user
from app.database.session import get_db
from app.embeddings.hashing import HashingEmbedder
from app.ingestion.pipeline import process_document
from app.ingestion.validation import ALLOWED_TYPES, validate_upload
from app.models.document import Document, DocumentChunk, DocumentMetadata
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.schemas.document import ChunkOut, DocumentOut, PreviewRequest
from app.storage.files import get_storage

router = APIRouter(tags=["documents"])


def get_owned_document(doc_id: int, db: Session, user: User) -> Document:
    """Ownership gate for documents (404, not 403, so other users' IDs are not revealed)."""
    doc = db.scalar(
        select(Document).join(KnowledgeBase, Document.kb_id == KnowledgeBase.id)
        .where(Document.id == doc_id, KnowledgeBase.owner_id == user.id)
    )
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


def _out(doc: Document, db: Session | None = None) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    if db is not None:
        rows = db.execute(select(DocumentMetadata.key, DocumentMetadata.value)
                          .where(DocumentMetadata.document_id == doc.id)).all()
        out.meta = {k: v for k, v in rows}
    return out


@router.post("/api/knowledge-bases/{kb_id}/documents", response_model=DocumentOut, status_code=202)
def upload_document(
    kb_id: int,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    strategy: str = Form("recursive"),
    chunk_size: int = Form(800),
    overlap: int = Form(100),
    parent_size: int = Form(2400),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    kb = get_owned_kb(kb_id, db, user)
    try:
        cfg = ChunkConfig(strategy=strategy, chunk_size=chunk_size, overlap=overlap, parent_size=parent_size)
    except ValidationError as exc:
        raise HTTPException(422, json.loads(exc.json()))

    filename = Path(file.filename or "").name[:255]
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in ALLOWED_TYPES:
        raise HTTPException(415, f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_TYPES))}")

    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"File exceeds the {get_settings().max_upload_mb} MB limit")
    try:
        validate_upload(ext, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document.id).where(Document.kb_id == kb.id, Document.content_hash == digest))
    if existing:
        raise HTTPException(409, f"Duplicate of existing document {existing}")

    storage = get_storage()
    key = storage.save(kb.id, ext, data)
    doc = Document(kb_id=kb.id, filename=filename, file_type=ext, size_bytes=len(data),
                   content_hash=digest, storage_path=key, chunk_config=cfg.model_dump())
    db.add(doc)
    try:
        db.commit()
    except IntegrityError:  # concurrent duplicate upload
        db.rollback()
        storage.delete(key)
        raise HTTPException(409, "Duplicate document")
    db.refresh(doc)
    background.add_task(process_document, doc.id)
    return _out(doc)


@router.get("/api/knowledge-bases/{kb_id}/documents", response_model=list[DocumentOut])
def list_documents(kb_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    docs = db.scalars(select(Document).where(Document.kb_id == kb.id).order_by(Document.id)).all()
    return [_out(d) for d in docs]


@router.get("/api/documents/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _out(get_owned_document(doc_id, db, user), db)


@router.get("/api/documents/{doc_id}/chunks", response_model=list[ChunkOut])
def list_chunks(doc_id: int, limit: int = 100, offset: int = 0,
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = get_owned_document(doc_id, db, user)
    limit = max(1, min(limit, 500))
    return db.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_index).limit(limit).offset(max(0, offset))
    ).all()


@router.post("/api/documents/{doc_id}/reindex", response_model=DocumentOut, status_code=202)
def reindex_document(doc_id: int, background: BackgroundTasks, config: ChunkConfig | None = None,
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = get_owned_document(doc_id, db, user)
    if doc.status == "processing":
        raise HTTPException(409, "Document is currently being processed")
    if config is not None:
        doc.chunk_config = config.model_dump()
    doc.status, doc.error = "pending", None
    db.commit()
    db.refresh(doc)
    background.add_task(process_document, doc.id)
    return _out(doc)


@router.delete("/api/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = get_owned_document(doc_id, db, user)
    key = doc.storage_path
    db.delete(doc)   # chunks and metadata cascade in the database
    db.commit()
    if key:
        get_storage().delete(key)


@router.post("/api/chunking/preview")
def preview_chunking(body: PreviewRequest, user: User = Depends(get_current_user)):
    """Run several chunking configs over the same text so they can be compared side by side."""
    results = []
    for cfg in body.configs:
        t = time.perf_counter()
        chunks = chunk_text(body.text, cfg, embedder=HashingEmbedder() if cfg.strategy == "semantic" else None)
        ms = round((time.perf_counter() - t) * 1000, 2)
        sizes = [len(c.text) for c in chunks] or [0]
        results.append({
            "config": cfg.model_dump(),
            "elapsed_ms": ms,
            "chunk_count": len(chunks),
            "avg_chars": round(sum(sizes) / len(sizes), 1),
            "min_chars": min(sizes),
            "max_chars": max(sizes),
            "chunks": [{"index": i, "text": c.text, "start": c.start, "end": c.end,
                        "level": c.level, "parent_index": c.parent_index} for i, c in enumerate(chunks)],
        })
    return {"results": results}