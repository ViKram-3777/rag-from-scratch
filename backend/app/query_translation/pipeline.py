import time

from sqlalchemy.orm import Session

from app.llm.base import LLMError, LLMProvider
from app.models.knowledge_base import KnowledgeBase
from app.models.user import User
from app.query_translation import techniques as T
from app.query_translation.classifier import classify_heuristic
from app.query_translation.self_query import load_schema, self_query
from app.reranking.registry import get_reranker
from app.reranking.service import rerank_hits
from app.retrieval.context import build_context
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.service import retrieve
from app.retrieval.sufficiency import judge_heuristic, judge_llm
from app.schemas.query import AdvancedSearchRequest, ContextOptions
from app.schemas.retrieval import MetadataFilter

ROUTE = {"semantic": "dense", "keyword": "sparse", "hybrid": "hybrid", "sql": "hybrid", "graph": "hybrid"}


def merge_filters(explicit: MetadataFilter | None, derived: MetadataFilter | None) -> MetadataFilter | None:
    """Explicit filters win per field; derived (self-query) filters fill the rest."""
    if derived is None:
        return explicit
    if explicit is None:
        return derived
    data = derived.model_dump(exclude_none=True)
    data.update(explicit.model_dump(exclude_none=True))
    if derived.meta and explicit.meta:
        data["meta"] = {**derived.meta, **explicit.meta}
    return MetadataFilter(**data)


def advanced_search(db: Session, user: User, kb: KnowledgeBase, req: AdvancedSearchRequest, llm: LLMProvider) -> dict:
    trace: list[dict] = []
    warnings: list[str] = []
    usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def add_usage(m: dict) -> None:
        usage["calls"] += 1
        usage["prompt_tokens"] += m["prompt_tokens"]
        usage["completion_tokens"] += m["completion_tokens"]

    def note(step: T.Step) -> None:
        trace.append({"stage": step.technique, "input": step.input, "output": step.output,
                      "ms": round(step.ms, 2), "llm": step.llm, "fallback": step.fallback})
        if step.llm:
            add_usage(step.llm)

    def attempt(stage: str, fn):
        """Run an LLM step; if the provider fails, record it and carry on without that step."""
        try:
            return fn()
        except LLMError as exc:
            warnings.append(f"{stage} skipped: {exc}")
            trace.append({"stage": stage, "error": str(exc)})
            return None

    query, filters, method = req.query, req.filters, req.method

    # ---- 1. query construction / translation (Phase 5) ----
    if req.self_query:
        schema = load_schema(db, kb.id)
        sq = attempt("self_query", lambda: self_query(llm, query, schema))
        if sq:
            note(sq.step)
            warnings.extend(sq.warnings)
            filters = merge_filters(filters, sq.filter)
            query = sq.query or query

    if req.strategy == "auto":
        st = attempt("classify", lambda: T.classify(llm, query))
        if st:
            note(st)
            label = st.output["label"]
        else:
            label = classify_heuristic(query)[0]
        method = ROUTE[label]
        trace.append({"stage": "routing", "label": label, "method": method})
        if label in ("sql", "graph"):
            warnings.append(f"Query looks like a {label} question; {label} retrieval is not built yet, "
                            "using hybrid text retrieval")

    variants: list[tuple[str, str]] = [("original", query)]
    dense_override: str | None = None
    strategy = req.strategy

    if strategy == "rewrite":
        st = attempt("rewrite", lambda: T.rewrite(llm, query))
        if st:
            note(st)
            variants = [("rewrite", st.output)]
    elif strategy in ("expand", "multi_query"):
        st = attempt(strategy, lambda: T.TECHNIQUES[strategy](llm, query, req.n))
        if st:
            note(st)
            variants += [(f"{strategy}_{i}", q) for i, q in enumerate(st.output, 1)]
    elif strategy == "decompose":
        st = attempt("decompose", lambda: T.decompose(llm, query, req.n))
        if st:
            note(st)
            if len(st.output) > 1:
                variants = [(f"sub_{i}", q) for i, q in enumerate(st.output, 1)]
    elif strategy == "step_back":
        st = attempt("step_back", lambda: T.step_back(llm, query))
        if st:
            note(st)
            if st.output:
                variants.append(("step_back", st.output))
    elif strategy == "hyde":
        st = attempt("hyde", lambda: T.hyde(llm, query))
        if st:
            note(st)
            if st.output:
                dense_override = st.output
                variants = [("hyde", query)]
                if method == "sparse":
                    warnings.append("HyDE only affects dense retrieval; sparse search used the original query")
            else:
                warnings.append("hyde passage unusable; used the original query")

    multi = len(variants) > 1
    effective = query if multi else variants[0][1]
    depth = max(req.top_k, req.rerank_top_n) if req.rerank else req.top_k   # candidates to retrieve
    reranker = get_reranker(req.rerank) if req.rerank else None
    rerank_summary: dict | None = None

    def apply_rerank(hs: list[dict]) -> list[dict]:
        nonlocal rerank_summary
        if reranker is None or not hs:
            return hs
        try:
            out, summary = rerank_hits(reranker, effective, hs, req.rerank_top_n)
        except Exception as exc:   # model download / load / runtime failure: keep the original order
            msg = f"{type(exc).__name__}: {exc}"[:300]
            warnings.append(f"rerank skipped: {msg}")
            trace.append({"stage": "rerank", "error": msg})
            return hs
        rerank_summary = summary
        trace.append({"stage": "rerank", **summary})
        return out

    # ---- 2. retrieval over the variants (Phase 4 retrievers + RRF across variants) ----
    per_k = min(max(req.candidate_k, depth), 100) if multi else depth
    results: list[tuple[str, str, list[dict]]] = []
    for name, vq in variants:
        sub = req.model_copy(update={"query": vq, "method": method, "filters": filters, "top_k": per_k,
                                     "candidate_k": max(req.candidate_k, per_k)})
        r = retrieve(db, user, kb, sub, dense_override=dense_override if name == "hyde" else None)
        trace.extend({**t, "variant": name} for t in r["trace"])
        results.append((name, vq, r["hits"]))

    if multi:
        fused = reciprocal_rank_fusion({n: [h["chunk_id"] for h in hs] for n, _, hs in results}, k=req.rrf_k)
        first_seen: dict[int, dict] = {}
        for _, _, hs in results:
            for h in hs:
                first_seen.setdefault(h["chunk_id"], h)
        hits = []
        for i, f in enumerate(fused[:depth], 1):
            h = dict(first_seen[f.chunk_id])
            h["scores"] = {**h["scores"], "rrf_multi": round(f.score, 6)}
            h["variant_ranks"], h["found_by"], h["rank"] = f.ranks, sorted(f.ranks), i
            hits.append(h)
        trace.append({"stage": "variant_fusion", "method": "reciprocal_rank_fusion", "rrf_k": req.rrf_k,
                      "variants": len(results), "fused_candidates": len(fused)})
    else:
        hits = results[0][2]

    # ---- 3. reranking (Phase 6) ----
    candidates = apply_rerank(hits)
    final = candidates[: req.top_k]

    ctx_opts = req.contextual or ContextOptions()

    def make_context(hs: list[dict]) -> dict:
        t = time.perf_counter()
        ctx = build_context(db, kb_id=kb.id, user_id=user.id, hits=hs, expand_parents=ctx_opts.expand_parents,
                            window=ctx_opts.window, dedupe=ctx_opts.dedupe,
                            coverage_threshold=ctx_opts.coverage_threshold)
        trace.append({"stage": "contextual_retrieval", "ms": round((time.perf_counter() - t) * 1000, 2),
                      "hits_in": len(hs), "blocks": len(ctx["blocks"]), "dropped": ctx["dropped"],
                      "expand_parents": ctx_opts.expand_parents, "window": ctx_opts.window,
                      "dedupe": ctx_opts.dedupe})
        return ctx

    def run_judge(opts, blocks: list[dict], round_no: int):
        if opts.judge == "llm":
            try:
                verdict, res = judge_llm(llm, effective, blocks, opts.max_followups)
                m = T.meta(res)
                add_usage(m)
                trace.append({"stage": "sufficiency_judge", "round": round_no, "judge": "llm",
                              "sufficient": verdict.sufficient, "missing": verdict.missing, "llm": m})
                return verdict
            except LLMError as exc:
                msg = f"LLM sufficiency judge unavailable ({exc}); used the lexical heuristic"
                if msg not in warnings:
                    warnings.append(msg)
        verdict = judge_heuristic(effective, blocks, opts.min_coverage)
        trace.append({"stage": "sufficiency_judge", "round": round_no, "judge": "heuristic",
                      "sufficient": verdict.sufficient, "missing": verdict.missing, "reason": verdict.reason})
        return verdict

    # ---- 4. active retrieval (Phase 6) ----
    context: dict | None = None
    active_report: dict | None = None
    if req.active:
        opts = req.active
        by_id = {h["chunk_id"]: h for h in candidates}
        pool = {"original": [h["chunk_id"] for h in candidates]}
        rounds: list[dict] = []
        executed, stop = 0, "sufficient"
        while True:
            context = make_context(final)
            verdict = run_judge(opts, context["blocks"], executed)
            rounds.append({"round": executed, "judge": verdict.source, "sufficient": verdict.sufficient,
                           "missing": verdict.missing, "reason": verdict.reason, "followup_queries": [],
                           "new_chunks": 0, "context_blocks": len(context["blocks"])})
            if verdict.sufficient:
                stop = "sufficient"
                break
            if executed >= opts.max_rounds:
                stop = "max_rounds"
                break
            queries = verdict.queries[: opts.max_followups]
            if not queries:
                stop = "no_followup_queries"
                break
            rounds[-1]["followup_queries"] = queries
            new_total = 0
            for qi, fq in enumerate(queries, start=1):
                label = f"followup_{executed + 1}_{qi}"
                sub = req.model_copy(update={"query": fq, "method": method, "filters": filters, "top_k": depth,
                                             "candidate_k": max(req.candidate_k, depth)})
                r = retrieve(db, user, kb, sub)
                trace.extend({**t, "variant": label} for t in r["trace"])
                new_total += sum(1 for h in r["hits"] if h["chunk_id"] not in by_id)
                for h in r["hits"]:
                    by_id.setdefault(h["chunk_id"], h)
                pool[label] = [h["chunk_id"] for h in r["hits"]]
            rounds[-1]["new_chunks"] = new_total
            executed += 1
            if new_total == 0:
                stop = "no_new_evidence"
                break
            fused = reciprocal_rank_fusion(pool, k=req.rrf_k)
            merged = []
            for i, f in enumerate(fused[:depth], start=1):
                h = dict(by_id[f.chunk_id])
                h["scores"] = {k: v for k, v in h["scores"].items() if k != "rerank"}
                h["scores"]["rrf_active"] = round(f.score, 6)
                h["found_by"], h["rank"] = sorted(f.ranks), i
                merged.append(h)
            candidates = apply_rerank(merged)   # rescored against the ORIGINAL question
            final = candidates[: req.top_k]
        active_report = {"rounds": rounds, "rounds_executed": executed, "stop_reason": stop,
                         "final_sufficient": rounds[-1]["sufficient"], "judge": rounds[-1]["judge"]}
    elif req.contextual:
        context = make_context(final)

    return {
        "query": req.query, "effective_query": effective,
        "strategy": strategy, "method": method,
        "filters_applied": filters.model_dump(mode="json", exclude_none=True) if filters else {},
        "variants": [{"name": n, "query": q, "hits": len(hs)} for n, q, hs in results],
        "hits": final, "rerank": rerank_summary,
        "context_blocks": context["blocks"] if context else None,
        "context_dropped": context["dropped"] if context else None,
        "active": active_report,
        "warnings": warnings, "llm": usage, "trace": trace,
    }