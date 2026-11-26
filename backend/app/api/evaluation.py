from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.knowledge_bases import get_owned_kb
from app.core.deps import get_current_user
from app.database.session import get_db
from app.evaluation.runner import schedule_run, start_run
from app.llm.base import LLMProvider
from app.llm.registry import get_llm
from app.models.document import Document
from app.models.evaluation import EvalDataset, EvalQuestion, EvalResult, EvalRun
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.schemas.evaluation import MAX_QUESTIONS, DatasetIn, QuestionIn, QuestionsImport, RunIn
from app.schemas.generation import AskRequest

router = APIRouter(tags=["evaluation"])


# ---- ownership gates (every lookup joins through knowledge_bases.owner_id) ----

def _owned_dataset(dataset_id: int, db: Session, user: User) -> EvalDataset:
    ds = db.scalar(select(EvalDataset).join(KnowledgeBase, EvalDataset.kb_id == KnowledgeBase.id)
                   .where(EvalDataset.id == dataset_id, KnowledgeBase.owner_id == user.id))
    if ds is None:
        raise HTTPException(404, "Dataset not found")
    return ds


def _owned_question(question_id: int, db: Session, user: User) -> tuple[EvalQuestion, EvalDataset]:
    row = db.execute(select(EvalQuestion, EvalDataset).join(EvalDataset, EvalQuestion.dataset_id == EvalDataset.id)
                     .join(KnowledgeBase, EvalDataset.kb_id == KnowledgeBase.id)
                     .where(EvalQuestion.id == question_id, KnowledgeBase.owner_id == user.id)).first()
    if row is None:
        raise HTTPException(404, "Question not found")
    return row[0], row[1]


def _owned_run(run_id: int, db: Session, user: User) -> EvalRun:
    run = db.scalar(select(EvalRun).join(KnowledgeBase, EvalRun.kb_id == KnowledgeBase.id)
                    .where(EvalRun.id == run_id, KnowledgeBase.owner_id == user.id))
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


# ---- serialisers ----

def _dataset_out(db: Session, ds: EvalDataset) -> dict:
    n_q = db.scalar(select(func.count()).select_from(EvalQuestion).where(EvalQuestion.dataset_id == ds.id))
    n_r = db.scalar(select(func.count()).select_from(EvalRun).where(EvalRun.dataset_id == ds.id))
    return {"id": ds.id, "kb_id": ds.kb_id, "name": ds.name, "description": ds.description,
            "question_count": n_q, "run_count": n_r, "created_at": ds.created_at}


def _kb_documents(db: Session, kb_id: int) -> dict[int, str]:
    return dict(db.execute(select(Document.id, Document.filename).where(Document.kb_id == kb_id)).all())


def _question_out(q: EvalQuestion, docs: dict[int, str]) -> dict:
    return {"id": q.id, "dataset_id": q.dataset_id, "question": q.question, "expected_answer": q.expected_answer,
            "relevant_documents": [{"id": d, "filename": docs.get(d), "missing": d not in docs}
                                   for d in q.relevant_document_ids or []],
            "created_at": q.created_at}


def _run_out(run: EvalRun) -> dict:
    return {"id": run.id, "dataset_id": run.dataset_id, "kb_id": run.kb_id, "name": run.name, "config": run.config,
            "include_generation": run.include_generation, "status": run.status, "error": run.error,
            "total": run.total, "done": run.done, "metrics": run.metrics, "created_at": run.created_at,
            "started_at": run.started_at, "finished_at": run.finished_at}


def _result_out(r: EvalResult) -> dict:
    return {"id": r.id, "question_id": r.question_id, "position": r.position, "question": r.question,
            "expected_answer": r.expected_answer, "relevant_document_ids": r.relevant_document_ids,
            "retrieved": r.retrieved, "retrieval_metrics": r.retrieval_metrics, "answer": r.answer,
            "answer_status": r.answer_status, "faithfulness": r.faithfulness, "answer_relevancy": r.answer_relevancy,
            "judge": r.judge, "latency_ms": r.latency_ms, "llm_calls": r.llm_calls, "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens, "error": r.error, "completed": r.completed}


def _resolve_documents(body: QuestionIn, docs: dict[int, str]) -> list[int]:
    """Validate document IDs against this knowledge base and resolve filenames (case-insensitive)."""
    unknown = [d for d in body.relevant_document_ids if d not in docs]
    if unknown:
        raise HTTPException(422, f"Documents not in this knowledge base: {unknown}")
    by_name: dict[str, list[int]] = {}
    for d, name in docs.items():
        by_name.setdefault(name.lower(), []).append(d)
    ids = list(body.relevant_document_ids)
    for name in body.relevant_filenames:
        match = by_name.get(name.strip().lower())
        if not match:
            raise HTTPException(422, f"No document named '{name}' in this knowledge base")
        ids.extend(match)
    return list(dict.fromkeys(ids))


def _question_count(db: Session, dataset_id: int) -> int:
    return db.scalar(select(func.count()).select_from(EvalQuestion).where(EvalQuestion.dataset_id == dataset_id))


# ---- datasets ----

@router.get("/api/knowledge-bases/{kb_id}/eval-datasets")
def list_datasets(kb_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    rows = db.scalars(select(EvalDataset).where(EvalDataset.kb_id == kb.id).order_by(EvalDataset.id.desc())).all()
    return [_dataset_out(db, ds) for ds in rows]


@router.post("/api/knowledge-bases/{kb_id}/eval-datasets", status_code=201)
def create_dataset(kb_id: int, body: DatasetIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    kb = get_owned_kb(kb_id, db, user)
    ds = EvalDataset(kb_id=kb.id, name=body.name, description=body.description)
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return _dataset_out(db, ds)


@router.get("/api/eval-datasets/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _dataset_out(db, _owned_dataset(dataset_id, db, user))


@router.patch("/api/eval-datasets/{dataset_id}")
def update_dataset(dataset_id: int, body: DatasetIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    ds = _owned_dataset(dataset_id, db, user)
    ds.name, ds.description = body.name, body.description
    db.commit()
    return _dataset_out(db, ds)


@router.delete("/api/eval-datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_owned_dataset(dataset_id, db, user))
    db.commit()
    return Response(status_code=204)


# ---- questions ----

@router.get("/api/eval-datasets/{dataset_id}/questions")
def list_questions(dataset_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ds = _owned_dataset(dataset_id, db, user)
    docs = _kb_documents(db, ds.kb_id)
    rows = db.scalars(select(EvalQuestion).where(EvalQuestion.dataset_id == ds.id).order_by(EvalQuestion.id)).all()
    return [_question_out(q, docs) for q in rows]


@router.post("/api/eval-datasets/{dataset_id}/questions", status_code=201)
def add_question(dataset_id: int, body: QuestionIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    ds = _owned_dataset(dataset_id, db, user)
    if _question_count(db, ds.id) >= MAX_QUESTIONS:
        raise HTTPException(422, f"A dataset holds at most {MAX_QUESTIONS} questions")
    docs = _kb_documents(db, ds.kb_id)
    q = EvalQuestion(dataset_id=ds.id, question=body.question, expected_answer=body.expected_answer,
                     relevant_document_ids=_resolve_documents(body, docs))
    db.add(q)
    db.commit()
    db.refresh(q)
    return _question_out(q, docs)


@router.post("/api/eval-datasets/{dataset_id}/questions/import", status_code=201)
def import_questions(dataset_id: int, body: QuestionsImport, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Add many questions at once. All or nothing: one invalid question rejects the whole import."""
    ds = _owned_dataset(dataset_id, db, user)
    if _question_count(db, ds.id) + len(body.questions) > MAX_QUESTIONS:
        raise HTTPException(422, f"A dataset holds at most {MAX_QUESTIONS} questions")
    docs = _kb_documents(db, ds.kb_id)
    created = []
    for i, item in enumerate(body.questions, start=1):
        try:
            ids = _resolve_documents(item, docs)
        except HTTPException as exc:
            raise HTTPException(422, f"Question {i}: {exc.detail}")
        q = EvalQuestion(dataset_id=ds.id, question=item.question, expected_answer=item.expected_answer,
                         relevant_document_ids=ids)
        db.add(q)
        created.append(q)
    db.commit()
    return {"imported": len(created)}


@router.put("/api/eval-questions/{question_id}")
def update_question(question_id: int, body: QuestionIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    q, ds = _owned_question(question_id, db, user)
    docs = _kb_documents(db, ds.kb_id)
    q.question, q.expected_answer = body.question, body.expected_answer
    q.relevant_document_ids = _resolve_documents(body, docs)
    db.commit()
    return _question_out(q, docs)


@router.delete("/api/eval-questions/{question_id}", status_code=204)
def delete_question(question_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q, _ = _owned_question(question_id, db, user)
    db.delete(q)
    db.commit()
    return Response(status_code=204)


# ---- runs ----

@router.get("/api/eval-datasets/{dataset_id}/runs")
def list_runs(dataset_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ds = _owned_dataset(dataset_id, db, user)
    return [_run_out(r) for r in db.scalars(select(EvalRun).where(EvalRun.dataset_id == ds.id)
                                            .order_by(EvalRun.id.desc())).all()]


@router.post("/api/eval-datasets/{dataset_id}/runs", status_code=202)
def create_run(dataset_id: int, body: RunIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
               llm: LLMProvider = Depends(get_llm)):
    """Evaluate the dataset with one pipeline configuration. Runs in the background; poll GET /api/eval-runs/{id}."""
    ds = _owned_dataset(dataset_id, db, user)
    try:   # same options, limits and defaults as /ask
        cfg = AskRequest(query="placeholder", **body.config).model_dump(mode="json", exclude={"query"})
    except ValidationError as exc:
        raise HTTPException(422, [{"loc": ["body", "config", *e["loc"]], "msg": e["msg"], "type": e["type"]}
                                  for e in exc.errors(include_url=False, include_context=False)])
    if _question_count(db, ds.id) == 0:
        raise HTTPException(422, "Add at least one question before running an evaluation")
    n_runs = db.scalar(select(func.count()).select_from(EvalRun).where(EvalRun.dataset_id == ds.id))
    run = EvalRun(dataset_id=ds.id, kb_id=ds.kb_id, name=(body.name or "").strip() or f"Run {n_runs + 1}",
                  config=cfg, include_generation=body.include_generation, status="queued")
    db.add(run)
    db.flush()
    start_run(db, run)
    db.commit()
    schedule_run(run.id, llm)
    db.refresh(run)
    return _run_out(run)


@router.get("/api/eval-runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    run = _owned_run(run_id, db, user)
    results = db.scalars(select(EvalResult).where(EvalResult.run_id == run.id).order_by(EvalResult.position)).all()
    return {**_run_out(run), "results": [_result_out(r) for r in results]}


@router.post("/api/eval-runs/{run_id}/cancel")
def cancel_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    run = _owned_run(run_id, db, user)
    if run.status in ("queued", "running"):
        run.status = "cancelled"
        db.commit()
    return _run_out(run)


@router.delete("/api/eval-runs/{run_id}", status_code=204)
def delete_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    run = _owned_run(run_id, db, user)
    if run.status in ("queued", "running"):
        raise HTTPException(409, "Cancel the run before deleting it")
    db.delete(run)
    db.commit()
    return Response(status_code=204)
