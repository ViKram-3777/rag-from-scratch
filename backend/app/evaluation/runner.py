"""Runs an evaluation: every question of a dataset through one pipeline configuration, scored per question
and aggregated. Runs in the RQ worker ("evaluation" queue), or inline in tests."""
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.evaluation.judges import judge_faithfulness, judge_relevancy
from app.evaluation.metrics import RETRIEVAL_METRICS, mean_or_none, ranked_documents, retrieval_metrics
from app.generation.engine import answer_question
from app.generation.metering import MeteredLLM
from app.llm.base import LLMError, LLMProvider
from app.llm.registry import build_llm
from app.models.document import Document
from app.models.evaluation import EvalQuestion, EvalResult, EvalRun
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.query_translation.pipeline import advanced_search
from app.retrieval.service import RetrievalError
from app.schemas.generation import AskRequest
from app.schemas.query import AdvancedSearchRequest

logger = logging.getLogger(__name__)
QUEUE = "evaluation"
ANSWERED = ("answered", "answered_without_retrieval")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _filenames(db, doc_ids: set[int]) -> dict[int, str]:
    if not doc_ids:
        return {}
    return dict(db.execute(select(Document.id, Document.filename).where(Document.id.in_(doc_ids))).all())


def _retrieve_only(db, user, kb, config: dict, question: str, llm) -> tuple[list[dict], dict]:
    fields = AdvancedSearchRequest.model_fields
    req = AdvancedSearchRequest(**{k: v for k, v in config.items() if k in fields}, query=question)
    r = advanced_search(db, user, kb, req, llm)
    return r["hits"], {"llm_calls": r["llm"]["calls"], "prompt_tokens": r["llm"]["prompt_tokens"],
                       "completion_tokens": r["llm"]["completion_tokens"]}


def _judge(llm: MeteredLLM, question: str, answer: str, blocks: list[dict]) -> tuple[float | None, float | None, dict]:
    info: dict = {"source": "llm", "warnings": []}
    faith = relevancy = None
    try:
        f = judge_faithfulness(llm, question, answer, blocks)
        faith, info["claims"] = f["score"], f["claims"]
        if f.get("ignored"):
            info["warnings"].append(f"ignored {f['ignored']} judge claim(s) that were not in the answer")
        if f.get("skipped_meta"):
            info["warnings"].append(f"skipped {f['skipped_meta']} statement(s) about missing information (not factual claims)")
        if f.get("verbatim"):
            info["warnings"].append(f"{f['verbatim']} claim(s) counted as supported: a passage states them word for word")
    except LLMError as exc:
        info["warnings"].append(f"faithfulness judge unavailable: {exc}")
    try:
        r = judge_relevancy(llm, question, answer)
        relevancy, info["relevancy_rating"], info["relevancy_reason"] = r["score"], r["rating"], r["reason"]
    except LLMError as exc:
        info["warnings"].append(f"relevancy judge unavailable: {exc}")
    return faith, relevancy, info


def _evaluate_one(db, run: EvalRun, user: User, kb: KnowledgeBase, res: EvalResult, llm) -> None:
    t = time.perf_counter()
    if run.include_generation:
        meter = MeteredLLM(llm)
        out = answer_question(db, user, kb, AskRequest(**run.config, query=res.question), meter)
        hits = (out.get("retrieval") or {}).get("hits") or []
        blocks = ((out.get("context") or {}).get("blocks")) or []
        res.answer, res.answer_status = out["answer"], out["status"]
        # judges score only real answers: an abstention has no claims and is counted separately
        if out["status"] in ANSWERED:
            judge_meter = MeteredLLM(llm)
            res.faithfulness, res.answer_relevancy, res.judge = _judge(judge_meter, res.question, out["answer"], blocks)
            if out["status"] == "answered_without_retrieval":
                res.faithfulness = None   # nothing was retrieved, so there is no context to be faithful to
            meter.calls += judge_meter.calls
        s = get_settings()
        u = meter.usage(s.llm_input_price_per_mtok, s.llm_output_price_per_mtok)
        res.llm_calls, res.prompt_tokens, res.completion_tokens = u["llm_calls"], u["prompt_tokens"], u["completion_tokens"]
    else:
        hits, usage = _retrieve_only(db, user, kb, run.config, res.question, llm)
        res.llm_calls, res.prompt_tokens, res.completion_tokens = (
            usage["llm_calls"], usage["prompt_tokens"], usage["completion_tokens"])
    docs = ranked_documents(hits)
    names = _filenames(db, set(docs))
    res.retrieved = [{"document_id": d, "filename": names.get(d, f"document {d}"), "rank": i}
                     for i, d in enumerate(docs, start=1)]
    res.retrieval_metrics = retrieval_metrics(hits, res.relevant_document_ids)
    res.latency_ms = round((time.perf_counter() - t) * 1000, 2)


def aggregate(results: list[EvalResult], include_generation: bool) -> dict:
    ok = [r for r in results if r.error is None]
    labelled = [r.retrieval_metrics for r in ok if r.retrieval_metrics]
    m: dict = {"questions": len(results), "errors": len(results) - len(ok), "labelled": len(labelled)}
    for name in RETRIEVAL_METRICS:
        m[name] = mean_or_none([x[name] for x in labelled])
    m["mean_latency_ms"] = mean_or_none([r.latency_ms for r in ok])
    m["llm_calls"] = sum(r.llm_calls for r in results)
    m["prompt_tokens"] = sum(r.prompt_tokens for r in results)
    m["completion_tokens"] = sum(r.completion_tokens for r in results)
    s = get_settings()
    m["estimated_cost_usd"] = round(m["prompt_tokens"] * s.llm_input_price_per_mtok / 1e6
                                    + m["completion_tokens"] * s.llm_output_price_per_mtok / 1e6, 6)
    if include_generation:
        m["faithfulness"] = mean_or_none([r.faithfulness for r in ok])
        m["answer_relevancy"] = mean_or_none([r.answer_relevancy for r in ok])
        m["abstention_rate"] = mean_or_none([0.0 if r.answer_status in ANSWERED else 1.0 for r in ok])
        m["judged"] = sum(1 for r in ok if r.faithfulness is not None or r.answer_relevancy is not None)
    return m


def start_run(db, run: EvalRun) -> None:
    """Snapshot the dataset's questions into result rows (call before scheduling)."""
    questions = db.scalars(select(EvalQuestion).where(EvalQuestion.dataset_id == run.dataset_id)
                           .order_by(EvalQuestion.id)).all()
    for i, q in enumerate(questions, start=1):
        db.add(EvalResult(run_id=run.id, question_id=q.id, position=i, question=q.question,
                          expected_answer=q.expected_answer, relevant_document_ids=list(q.relevant_document_ids or [])))
    run.total, run.done = len(questions), 0


def run_evaluation(run_id: int, llm: LLMProvider | None = None) -> None:
    with SessionLocal() as db:
        run = db.get(EvalRun, run_id)
        if run is None or run.status not in ("queued", "running"):
            return
        run.status, run.started_at, run.error = "running", run.started_at or _now(), None
        db.commit()
        try:
            kb = db.get(KnowledgeBase, run.kb_id)
            user = db.get(User, kb.owner_id)
            if llm is None:
                try:
                    llm = build_llm(get_settings())
                except LLMError as exc:
                    if run.include_generation:
                        raise
                    llm = _Unavailable(str(exc))   # retrieval-only runs need the LLM only for translation steps
            pending = db.scalars(select(EvalResult).where(EvalResult.run_id == run.id, EvalResult.completed.is_(False))
                                 .order_by(EvalResult.position)).all()
            for res in pending:
                db.refresh(run, ["status"])
                if run.status == "cancelled":
                    break
                try:
                    _evaluate_one(db, run, user, kb, res, llm)
                except Exception as exc:   # one bad question must not sink the whole run
                    db.rollback()
                    if not isinstance(exc, (LLMError, RetrievalError)):
                        logger.exception("Evaluation run %s: question %s failed", run_id, res.position)
                    res = db.get(EvalResult, res.id)
                    detail = getattr(exc, "message", None) or str(exc)
                    res.error = (detail if isinstance(exc, (LLMError, RetrievalError)) else f"{type(exc).__name__}: {detail}")[:500]
                res.completed = True
                run = db.get(EvalRun, run_id)
                run.done += 1
                db.commit()
            run = db.get(EvalRun, run_id)
            results = db.scalars(select(EvalResult).where(EvalResult.run_id == run.id)).all()
            run.metrics = aggregate([r for r in results if r.completed], run.include_generation)
            if run.status != "cancelled":
                run.status = "done"
            run.finished_at = _now()
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Evaluation run %s failed", run_id)
            run = db.get(EvalRun, run_id)
            if run is not None:
                run.status, run.finished_at = "failed", _now()
                run.error = f"{type(exc).__name__}: {exc}"[:500]
                db.commit()


class _Unavailable:
    """Stands in for a misconfigured LLM so a retrieval-only run can still finish its non-LLM steps."""
    name, model = "unavailable", "none"

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def complete(self, *a, **kw):
        raise LLMError(f"LLM provider not available: {self.reason}")


def schedule_run(run_id: int, llm: LLMProvider | None = None) -> None:
    s = get_settings()
    try:
        if s.job_backend == "inline":
            run_evaluation(run_id, llm)   # tests pass their scripted LLM through
        else:
            from redis import Redis
            from rq import Queue
            Queue(QUEUE, connection=Redis.from_url(s.redis_url)).enqueue(
                "app.evaluation.runner.run_evaluation", run_id, job_timeout=6 * 3600)
    except Exception as exc:
        logger.exception("Could not schedule evaluation run %s", run_id)
        with SessionLocal() as db:
            run = db.get(EvalRun, run_id)
            if run is not None and run.status == "queued":
                run.status, run.error = "failed", f"Could not enqueue run: {type(exc).__name__}"
                run.finished_at = _now()
                db.commit()
