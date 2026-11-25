import pytest

from app.core.config import get_settings
from app.generation.prompts import INSUFFICIENT_MESSAGE, WITHHELD_MESSAGE
from app.llm.base import LLMResult
from tests.conftest import register_and_login
from tests.helpers import DownLLM, TaskLLM
from tests.test_retrieval import _setup   # cats, postgres, rag, bread: one short chunk each

BASE = dict(query="postgres index planner", method="sparse", top_k=3)
GOOD = "Postgres uses an index scan when the query planner expects few rows [1]."


def _ask(client, h, kb, **body):
    return client.post(f"/api/knowledge-bases/{kb}/ask", headers=h, json=body)


def _stages(body):
    return [t["stage"] for t in body["trace"]]


def _labels(label, n=6):
    return {"grades": [{"block": i, "label": label} for i in range(1, n + 1)]}


def test_standard_answer_with_valid_citations(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(answer=GOOD))
    r = _ask(client, h, kb, **BASE, temperature=0.3, max_answer_tokens=200)
    b = r.json()
    assert r.status_code == 200 and b["status"] == "answered" and b["abstained"] is False
    assert b["verified"] is False and b["verification"]["support"] is None   # standard mode never claims verified
    c = b["citations"][0]
    assert (c["marker"], c["filename"], c["start_char"]) == (1, "postgres.txt", 0) and "index" in c["snippet"]
    assert b["context"]["blocks"][0]["cited"] is True and b["verification"]["citations"]["valid_markers"] == [1]
    assert b["usage"]["llm_calls"] == 1 and b["query_id"] and b["retrieval"]["hits"][0]["filename"] == "postgres.txt"
    call = llm.calls[0]
    assert call["system"].startswith("TASK: answer") and (call["temperature"], call["max_tokens"]) == (0.3, 200)
    assert "[1] source: postgres.txt" in call["prompt"] and "<query>postgres index planner</query>" in call["prompt"]


def test_nonexistent_citation_markers_are_removed(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer="Postgres uses an index scan [1][7]."))
    b = _ask(client, h, kb, **BASE).json()
    assert b["answer"] == "Postgres uses an index scan [1]." and [c["marker"] for c in b["citations"]] == [1]
    assert b["verification"]["citations"]["removed_invalid_markers"] == [7]
    assert any("do not exist" in w for w in b["warnings"])


def test_missing_citations_trigger_a_regeneration_with_feedback(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(answer=["Postgres uses an index scan.", "Postgres uses an index scan [1]."]))
    b = _ask(client, h, kb, **BASE).json()
    assert b["status"] == "answered" and len(b["citations"]) == 1 and b["verification"]["regenerations"] == 1
    assert len(llm.tasks("answer")) == 2 and "<feedback>" in llm.tasks("answer")[1]["prompt"]
    assert "must cite" in llm.tasks("answer")[1]["prompt"]


def test_no_citations_without_regeneration_is_flagged_not_hidden(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer="Postgres uses an index scan."))
    b = _ask(client, h, kb, **BASE, max_regenerations=0).json()
    assert b["status"] == "answered" and b["citations"] == [] and b["verified"] is False
    assert any("no valid citations" in w for w in b["warnings"])


def test_model_reports_insufficient_context(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer="INSUFFICIENT_CONTEXT"))
    b = _ask(client, h, kb, **BASE).json()
    assert b["status"] == "insufficient_context" and b["abstained"] is True and b["answer"] == INSUFFICIENT_MESSAGE
    assert b["abstain_reason"] == "model_reported_insufficient_context" and b["citations"] == []


def test_no_retrieval_results_means_no_generation_call(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(answer=GOOD))
    b = _ask(client, h, kb, query="zebra giraffe", method="sparse").json()
    assert b["status"] == "insufficient_context" and b["abstain_reason"] == "no_retrieval_results"
    assert b["answer"] == INSUFFICIENT_MESSAGE and llm.tasks("answer") == [] and b["context"] is None


def test_token_budget_truncates_and_drops(client, use_llm):
    text = " ".join(f"postgres word{i}" for i in range(300)).encode()
    h, kb, _ = _setup(client, docs={"long.txt": text})
    use_llm(TaskLLM(answer="Postgres words are listed [1]."))
    b = _ask(client, h, kb, query="postgres", method="sparse", top_k=5, context_token_budget=200).json()
    rep = b["context"]["budget"]["blocks"]
    assert len(b["context"]["blocks"]) == 1 and b["context"]["blocks"][0]["truncated"] is True
    assert rep[0]["action"] == "truncated" and len(rep) >= 2
    assert all(x["action"] == "dropped" and x["reason"] == "token_budget" for x in rep[1:])
    assert b["context"]["budget"]["used_tokens"] <= 200 and b["citations"][0]["truncated"] is True


def test_relevance_filter_drops_irrelevant_blocks(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(grade_blocks={"grades": [{"block": 1, "label": "relevant"}, {"block": 2, "label": "irrelevant"}]},
                    answer=GOOD))
    b = _ask(client, h, kb, query="postgres cat", method="sparse", top_k=5, relevance_filter="llm").json()
    assert len(b["context"]["blocks"]) == 1 and b["context"]["blocks"][0]["relevance"] == "relevant"
    grading = next(t for t in b["trace"] if t["stage"] == "relevance_grading")
    assert len(grading["grades"]) == 2 and grading["source"] == "llm"


def test_self_rag_verified_answer(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(retrieval_decision={"retrieve": True, "reason": "factual"}, grade_blocks=_labels("relevant"),
                          answer=GOOD, verify_support={"verdict": "supported", "unsupported_claims": [],
                                                       "reason": "matches passage 1"}))
    b = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert b["status"] == "answered" and b["verified"] is True
    assert b["verification"]["support"]["level"] == "supported" and b["verification"]["support"]["source"] == "llm"
    assert _stages(b) == ["retrieval_decision", "retrieval", "relevance_grading", "context_assembly", "generation",
                          "support_verification"]
    assert b["usage"]["llm_calls"] == 4 and len(llm.tasks("verify_support")) == 1
    assert "<answer>" in llm.tasks("verify_support")[0]["prompt"]


def test_self_rag_regenerates_after_unsupported_claim(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(
        grade_blocks=_labels("relevant"),
        answer=["Postgres is a fruit [1].", "Postgres uses an index scan [1]."],
        verify_support=[{"verdict": "partially_supported", "unsupported_claims": ["Postgres is a fruit"], "reason": "x"},
                        {"verdict": "supported", "unsupported_claims": [], "reason": "ok"}]))
    b = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert b["status"] == "answered" and b["verified"] is True and b["verification"]["regenerations"] == 1
    assert b["answer"] == "Postgres uses an index scan [1]." and len(llm.tasks("answer")) == 2
    assert "Postgres is a fruit" in llm.tasks("answer")[1]["prompt"]


def test_self_rag_withholds_an_answer_it_cannot_verify(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(grade_blocks=_labels("relevant"), answer="Postgres is a fruit [1].",
                          verify_support={"verdict": "not_supported", "unsupported_claims": ["fruit"], "reason": "r"}))
    b = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert b["status"] == "withheld_unsupported" and b["abstained"] is True and b["answer"] == WITHHELD_MESSAGE
    assert "fruit" not in b["answer"] and b["citations"] == [] and len(llm.tasks("answer")) == 2
    assert next(t for t in b["trace"] if t["stage"] == "withheld")["draft"].startswith("Postgres is a fruit")


def test_self_rag_skips_retrieval_when_not_needed(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(retrieval_decision={"retrieve": False, "reason": "greeting"}, direct_answer="Hello! How can I help?"))
    b = _ask(client, h, kb, query="hello there", mode="self_rag").json()
    assert b["status"] == "answered_without_retrieval" and b["answer"] == "Hello! How can I help?"
    assert b["citations"] == [] and b["context"] is None and b["retrieval"] is None and b["verified"] is False
    assert _stages(b) == ["retrieval_decision", "direct_generation"]
    assert any("general knowledge" in w for w in b["warnings"])


def test_self_rag_abstains_when_nothing_is_relevant(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(grade_blocks=_labels("irrelevant"), answer=GOOD))
    b = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert b["status"] == "insufficient_context" and b["abstain_reason"] == "no_relevant_context"
    assert llm.tasks("answer") == []


def test_self_rag_falls_back_to_heuristics_when_the_llm_helpers_fail(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer=GOOD))        # decision, grader and judge are unscripted, so they fail like an outage
    b = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert b["status"] == "answered" and b["verified"] is False
    assert b["verification"]["support"]["source"] == "heuristic" and b["verification"]["support"]["level"] == "supported"
    joined = " ".join(b["warnings"])
    assert "retrieval decision unavailable" in joined and "relevance grader unavailable" in joined
    assert "support judge unavailable" in joined


def test_crag_correct_retrieval_needs_no_correction(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(grade_blocks=_labels("relevant"), answer=GOOD))
    b = _ask(client, h, kb, **BASE, mode="crag").json()
    assert b["status"] == "answered" and b["retrieval_quality"]["final"] == "correct"
    assert b["retrieval_quality"]["corrections"] == [] and llm.tasks("rewrite") == []
    assert b["usage"]["llm_calls"] == 2


def test_crag_corrective_retrieval_recovers(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(grade_blocks=[_labels("irrelevant", 1), _labels("relevant")],
                    rewrite={"rewritten": "postgres index planner"}, answer=GOOD))
    b = _ask(client, h, kb, query="bread", method="sparse", top_k=3, mode="crag").json()
    q = b["retrieval_quality"]
    assert (q["initial"], q["final"]) == ("incorrect", "correct") and q["corrections"][0]["action"] == "rewrite"
    assert q["corrections"][0]["effective_query"] == "postgres index planner" and q["corrections"][0]["new_blocks"] >= 1
    assert b["status"] == "answered" and b["context"]["blocks"][0]["filename"] == "postgres.txt"
    assert all(x["filename"] != "bread.txt" for x in b["context"]["blocks"])      # the irrelevant block was dropped
    assert "corrective_retrieval" in _stages(b) and any("no web-search" in w for w in b["warnings"])


def test_crag_gives_up_after_the_correction_budget(client, use_llm):
    h, kb, _ = _setup(client)
    llm = use_llm(TaskLLM(grade_blocks=_labels("irrelevant"), rewrite={"rewritten": "zzz"},
                          step_back={"step_back": "general topic"}, answer=GOOD))
    b = _ask(client, h, kb, query="bread", method="sparse", mode="crag", max_corrections=2).json()
    assert b["status"] == "insufficient_context" and b["abstain_reason"] == "retrieval_incorrect_after_corrections"
    assert [c["action"] for c in b["retrieval_quality"]["corrections"]] == ["rewrite", "step_back"]
    assert b["retrieval_quality"]["final"] == "incorrect" and llm.tasks("answer") == []


def test_crag_ambiguous_evidence_is_used_after_corrections(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(grade_blocks=_labels("partial"), rewrite={"rewritten": "cats"}, answer=GOOD))
    b = _ask(client, h, kb, query="bread", method="sparse", mode="crag", max_corrections=1).json()
    q = b["retrieval_quality"]
    assert (q["initial"], q["final"]) == ("ambiguous", "ambiguous") and len(q["corrections"]) == 1
    assert b["status"] == "answered" and all(x["relevance"] == "partial" for x in b["context"]["blocks"])


def test_usage_and_cost_estimate(client, use_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_input_price_per_mtok", 1e6)     # $1 per input token
    monkeypatch.setattr(get_settings(), "llm_output_price_per_mtok", 2e6)    # $2 per output token
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer=GOOD))
    u = _ask(client, h, kb, **BASE).json()["usage"]
    assert (u["llm_calls"], u["prompt_tokens"], u["completion_tokens"]) == (1, 10, 5)
    assert u["estimated_cost_usd"] == pytest.approx(20.0) and u["token_counts_estimated"] is False
    assert u["calls"][0]["task"] == "answer"


def test_token_counts_are_estimated_when_the_provider_reports_none(client, use_llm):
    class ZeroUsage:
        name, model = "zero", "zero-1"

        def complete(self, system, prompt, **kw):
            return LLMResult(GOOD, "zero", "zero-1", 0, 0, 1.0)

    h, kb, _ = _setup(client)
    use_llm(ZeroUsage())
    u = _ask(client, h, kb, **BASE).json()["usage"]
    assert u["token_counts_estimated"] is True and u["prompt_tokens"] > 0 and u["completion_tokens"] > 0


def test_history_is_persisted_and_private(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(TaskLLM(answer=GOOD))
    body = _ask(client, h, kb, **BASE).json()
    qid = body["query_id"]
    rows = client.get(f"/api/knowledge-bases/{kb}/queries", headers=h).json()
    assert [q["id"] for q in rows] == [qid] and rows[0]["question"] == "postgres index planner"
    assert rows[0]["status"] == "answered" and rows[0]["llm_calls"] == 1
    d = client.get(f"/api/queries/{qid}", headers=h).json()
    assert d["answer"] == body["answer"] and d["citations"][0]["filename"] == "postgres.txt" and d["trace"]
    assert {r["stage"] for r in d["retrieval_results"]} == {"retrieved", "context"}
    # the retrieval sub-stages are kept under the retrieval span for the Pipeline Visualizer
    stored = next(t for t in d["trace"] if t["stage"] == "retrieval")
    assert [t["stage"] for t in stored["stages"]] == [t["stage"] for t in body["retrieval"]["trace"]]
    assert "stages" not in next(t for t in body["trace"] if t["stage"] == "retrieval")   # live response unchanged
    bob = register_and_login(client, "bob@example.com")
    assert client.get(f"/api/queries/{qid}", headers=bob).status_code == 404
    assert client.get(f"/api/knowledge-bases/{kb}/queries", headers=bob).status_code == 404


def test_ask_isolation_validation_and_provider_errors(client, use_llm):
    alice, kb, _ = _setup(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    llm = use_llm(TaskLLM(answer=GOOD))
    assert _ask(client, bob, kb, **BASE).status_code == 404 and llm.calls == []
    assert _ask(client, alice, kb, **BASE, mode="magic").status_code == 422
    assert _ask(client, alice, kb, **BASE, temperature=2).status_code == 422
    assert _ask(client, alice, kb, **BASE, context_token_budget=10).status_code == 422
    assert client.post(f"/api/knowledge-bases/{kb}/ask", json=BASE).status_code == 401
    use_llm(DownLLM())
    r = _ask(client, alice, kb, **BASE)
    assert r.status_code == 503 and "provider down" in r.json()["detail"]
    assert client.get(f"/api/knowledge-bases/{kb}/queries", headers=alice).json() == []   # failed asks are not saved


def test_end_to_end_with_the_deterministic_mock_provider(client):
    h, kb, _ = _setup(client)
    std = _ask(client, h, kb, **BASE).json()
    assert std["status"] == "answered" and std["citations"][0]["filename"] == "postgres.txt" and std["verified"] is False
    assert std["usage"]["provider"] == "mock"
    srag = _ask(client, h, kb, **BASE, mode="self_rag").json()
    assert srag["status"] == "answered" and srag["verified"] is True
    assert srag["verification"]["support"]["level"] == "supported"
    off = _ask(client, h, kb, query="quantum chromodynamics gluons", method="sparse").json()
    assert off["status"] == "insufficient_context"