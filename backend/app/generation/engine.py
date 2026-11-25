import time
from collections import defaultdict

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.generation import citations as C
from app.generation.budget import fit_blocks
from app.generation.grading import classify_retrieval, decide_retrieval, grade_blocks
from app.generation.metering import MeteredLLM
from app.generation.prompts import (ANSWER_SYSTEM, DIRECT_SYSTEM, INSUFFICIENT, INSUFFICIENT_MESSAGE,
                                    WITHHELD_MESSAGE, build_answer_prompt, neutralise)
from app.generation.tokens import estimate_tokens
from app.generation.verification import verify_support
from app.llm.base import LLMError, LLMProvider
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.query_translation.pipeline import advanced_search
from app.retrieval.context import covered_fraction
from app.schemas.generation import AskRequest
from app.schemas.query import ContextOptions
from app.schemas.retrieval import MetadataFilter

CORRECTIONS = ("rewrite", "step_back", "multi_query")   # tried in this order by CRAG


class _Seen:
    """Spans already considered, so corrective retrieval only grades genuinely new evidence."""

    def __init__(self) -> None:
        self.spans: dict[int, list[tuple[int, int]]] = defaultdict(list)

    def add(self, b: dict) -> None:
        self.spans[b["document_id"]].append((b["start_char"], b["end_char"]))

    def covers(self, b: dict) -> bool:
        return covered_fraction(self.spans[b["document_id"]], b["start_char"], b["end_char"]) >= 0.8


def _ms(t: float) -> float:
    return round((time.perf_counter() - t) * 1000, 2)


def _context_view(used: list[dict] | None, cited: set[int]) -> list[dict] | None:
    if used is None:
        return None
    return [{"marker": i, "document_id": b["document_id"], "filename": b["filename"],
             "start_char": b["start_char"], "end_char": b["end_char"], "chunk_ids": b["chunk_ids"],
             "truncated": b.get("truncated", False), "estimated_tokens": estimate_tokens(b["content"]),
             "cited": i in cited, "relevance": b.get("relevance"), "content": b["content"]}
            for i, b in enumerate(used, start=1)]


def answer_question(db: Session, user: User, kb: KnowledgeBase, req: AskRequest, llm: LLMProvider) -> dict:
    s = get_settings()
    meter = MeteredLLM(llm)
    trace: list[dict] = []
    warnings: list[str] = []
    state: dict = {"retrieval": None, "quality": None}
    t_total = time.perf_counter()
    mode = req.mode
    do_verify = req.verify_support if req.verify_support is not None else mode == "self_rag"
    use_grader = mode in ("self_rag", "crag") or req.relevance_filter != "none"
    llm_grader = mode in ("self_rag", "crag") or req.relevance_filter == "llm"

    def stage(name: str, t0: float, **info) -> None:
        trace.append({"stage": name, "ms": _ms(t0), **info})

    def warn(msg: str) -> None:
        if msg and msg not in warnings:
            warnings.append(msg)

    def finish(status: str, answer: str, *, reason=None, used=None, budget=None, cited=(), citations=None,
               verification=None, verified=False) -> dict:
        return {
            "question": req.query, "mode": mode, "status": status, "answer": answer,
            "abstained": status in ("insufficient_context", "withheld_unsupported"),
            "abstain_reason": reason, "verified": verified, "citations": citations or [],
            "context": None if used is None else {"blocks": _context_view(used, set(cited)), "budget": budget},
            "verification": verification, "retrieval": state["retrieval"], "retrieval_quality": state["quality"],
            "usage": meter.usage(s.llm_input_price_per_mtok, s.llm_output_price_per_mtok),
            "latency_ms": _ms(t_total), "warnings": warnings, "trace": trace}

    def abstain(reason: str, **kw) -> dict:
        trace.append({"stage": "abstain", "reason": reason})
        return finish("insufficient_context", INSUFFICIENT_MESSAGE, reason=reason, **kw)

    # ---- Self-RAG: does this message need retrieval at all? ----
    if mode == "self_rag":
        t = time.perf_counter()
        need, why = True, "default: retrieve"
        try:
            need, why = decide_retrieval(meter, req.query)
        except LLMError as exc:
            warn(f"retrieval decision unavailable ({exc}); retrieving")
        stage("retrieval_decision", t, retrieve=need, reason=why)
        if not need:
            t = time.perf_counter()
            res = meter.complete(DIRECT_SYSTEM, f"<query>{neutralise(req.query, 'query')}</query>",
                                 temperature=req.temperature, max_tokens=req.max_answer_tokens)
            stage("direct_generation", t)
            warn("Answered from the model's general knowledge without consulting your documents; "
                 "nothing was checked against them.")
            return finish("answered_without_retrieval", res.text.strip())

    # ---- retrieval (translation, hybrid search, rerank, parent expansion, active retrieval) ----
    t = time.perf_counter()
    base = req.model_copy(update={"contextual": req.contextual or ContextOptions()})
    r = advanced_search(db, user, kb, base, meter)
    for w in r["warnings"]:
        warn(w)
    blocks = r["context_blocks"] or []
    state["retrieval"] = {
        "effective_query": r["effective_query"], "strategy": r["strategy"], "method": r["method"],
        "filters_applied": r["filters_applied"], "variants": r["variants"], "rerank": r["rerank"],
        "active": r["active"], "trace": r["trace"],
        "hits": [{"chunk_id": h["chunk_id"], "document_id": h["document_id"], "filename": h["filename"],
                  "rank": h.get("rank", i), "scores": h["scores"]} for i, h in enumerate(r["hits"], start=1)]}
    stage("retrieval", t, hits=len(r["hits"]), blocks=len(blocks), method=r["method"],
          strategy=r["strategy"], effective_query=r["effective_query"])

    candidates = [dict(b) for b in blocks[: req.max_context_blocks]]

    def grade(bs: list[dict], label: str) -> None:
        t0 = time.perf_counter()
        grades, info = grade_blocks(meter, req.query, bs, use_llm=llm_grader)
        for w in info["warnings"]:
            warn(w)
        for b, g in zip(bs, grades):
            b["relevance"] = g["label"]
        stage("relevance_grading", t0, label=label, source=info["source"],
              grades=[{"filename": b["filename"], "label": b["relevance"]} for b in bs])

    pool = candidates
    if use_grader and candidates:
        grade(candidates, "initial")

    # ---- Corrective RAG: retry retrieval when the evidence is poor ----
    if mode == "crag":
        def counts(bs: list[dict]) -> tuple[int, int]:
            return (sum(b.get("relevance") == "relevant" for b in bs),
                    sum(b.get("relevance") == "partial" for b in bs))

        quality0 = classify_retrieval(*counts(pool))
        quality, corrections = quality0, []
        seen = _Seen()
        for b in pool:
            seen.add(b)
        while quality != "correct" and len(corrections) < req.max_corrections:
            action = CORRECTIONS[len(corrections)]
            t = time.perf_counter()
            top_k = min(max(req.top_k, 5) * 2, 20)
            sub = req.model_copy(update={
                "strategy": action, "method": "hybrid", "active": None, "self_query": False, "top_k": top_k,
                "candidate_k": max(req.candidate_k, top_k), "contextual": req.contextual or ContextOptions(),
                "filters": MetadataFilter(**r["filters_applied"]) if r["filters_applied"] else None})
            cr = advanced_search(db, user, kb, sub, meter)
            for w in cr["warnings"]:
                warn(w)
            new = [dict(b) for b in (cr["context_blocks"] or [])[: req.max_context_blocks]]
            new = [b for b in new if not seen.covers(b)]
            for b in new:
                seen.add(b)
            if new:
                grade(new, f"correction_{len(corrections) + 1}:{action}")
            pool = pool + new
            quality = classify_retrieval(*counts(pool))
            corrections.append({"action": action, "effective_query": cr["effective_query"],
                                "new_blocks": len(new), "quality_after": quality})
            stage("corrective_retrieval", t, **corrections[-1])
        state["quality"] = {"initial": quality0, "final": quality, "corrections": corrections}
        warn("Corrective retrieval searches only this knowledge base (there is no web-search fallback).")

    kept = [b for b in pool if b.get("relevance") != "irrelevant"] if use_grader else pool
    if not kept:
        if mode == "crag":
            reason = "retrieval_incorrect_after_corrections" if state["quality"]["corrections"] else "retrieval_incorrect"
        else:
            reason = "no_relevant_context" if use_grader else "no_retrieval_results"
        return abstain(reason)

    # ---- context window management ----
    room = s.llm_context_window - req.max_answer_tokens - 700   # 700 tokens for instructions and question
    budget_tokens = max(200, min(req.context_token_budget, room))
    if budget_tokens < req.context_token_budget:
        warn("Context budget reduced to fit the model's context window (LLM_CONTEXT_WINDOW).")
    used, budget = fit_blocks(kept, budget_tokens, req.max_context_blocks)
    stage("context_assembly", time.perf_counter(), blocks=len(used), used_tokens=budget["used_tokens"],
          budget_tokens=budget_tokens)
    if not used:
        return abstain("context_does_not_fit_budget", used=[], budget=budget)

    # ---- generation, citation checks, optional support verification and regeneration ----
    feedback = None
    regenerations = 0
    while True:
        t = time.perf_counter()
        res = meter.complete(ANSWER_SYSTEM, build_answer_prompt(req.query, used, feedback),
                             temperature=req.temperature, max_tokens=req.max_answer_tokens)
        raw = res.text.strip()
        stage("generation", t, attempt=regenerations + 1, chars=len(raw))
        if raw.startswith(INSUFFICIENT):
            return abstain("model_reported_insufficient_context", used=used, budget=budget)
        raw = raw.replace(INSUFFICIENT, "").strip()
        if not raw:
            return abstain("empty_generation", used=used, budget=budget)
        cleaned, valid, invalid = C.validate_markers(raw, len(used))
        analysis = C.analyze(cleaned, used)
        problems: list[str] = []
        if not valid:
            problems.append("Your answer must cite the numbered passages it uses, like [1]. Add citations.")
        support = None
        if do_verify:
            t = time.perf_counter()
            support = verify_support(meter, req.query, cleaned, used, analysis)
            stage("support_verification", t, level=support["level"], source=support["source"],
                  unsupported_claims=support["unsupported_claims"])
            if support["level"] != "supported":
                claims = "; ".join(support["unsupported_claims"]) or "some claims"
                problems.append(f"These claims are not supported by the context: {claims}. Remove or correct "
                                "them and state only what the passages say.")
        if problems and regenerations < req.max_regenerations:
            feedback = " ".join(problems)
            regenerations += 1
            trace.append({"stage": "regenerate", "reasons": problems})
            continue
        break

    if invalid:
        warn(f"The model cited passage numbers that do not exist ({invalid}); those markers were removed.")
    if not valid:
        warn("The answer contains no valid citations, so it cannot be traced to a source.")
    if support and support.get("warning"):
        warn(support["warning"])
    if support and support["level"] == "partially_supported":
        warn("Some claims could not be verified against the context: "
             + ("; ".join(support["unsupported_claims"]) or "see verification details") + ".")
    if not do_verify and (analysis["uncited_count"] or analysis["weak_count"]):
        warn(f"{analysis['uncited_count']} sentence(s) have no citation and {analysis['weak_count']} have weak word "
             "overlap with their cited passage (heuristic check; claims were not verified by a judge).")
    verification = {
        "citations": {"valid_markers": valid, "removed_invalid_markers": invalid,
                      "uncited_sentences": analysis["uncited_count"], "weak_sentences": analysis["weak_count"],
                      "sentences": analysis["sentences"]},
        "support": support, "regenerations": regenerations}

    if support and support["level"] == "not_supported":
        trace.append({"stage": "withheld", "draft": cleaned[:500]})
        return finish("withheld_unsupported", WITHHELD_MESSAGE, reason="unsupported_by_context",
                      used=used, budget=budget, verification=verification)

    cites = [{"marker": n, "document_id": used[n - 1]["document_id"], "filename": used[n - 1]["filename"],
              "chunk_ids": used[n - 1]["chunk_ids"], "start_char": used[n - 1]["start_char"],
              "end_char": used[n - 1]["end_char"], "truncated": used[n - 1].get("truncated", False),
              "snippet": used[n - 1]["content"][:300]} for n in valid]
    verified = bool(support and support["level"] == "supported" and support["source"] == "llm" and valid)
    return finish("answered", cleaned, used=used, budget=budget, cited=valid, citations=cites,
                  verification=verification, verified=verified)