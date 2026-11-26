import math

import pytest

from app.database.session import SessionLocal
from app.evaluation import metrics as M
from app.evaluation.judges import judge_faithfulness, judge_relevancy
from app.evaluation.runner import run_evaluation
from app.llm.base import LLMError
from app.llm.mock import MockLLM
from app.models.evaluation import EvalRun
from tests.conftest import register_and_login
from tests.helpers import DownLLM, TaskLLM
from tests.test_retrieval import _setup   # cats, postgres, rag, bread: one short chunk each

GOOD = "Postgres uses an index scan when the query planner expects few rows [1]."
SPARSE = {"method": "sparse", "top_k": 3}


# ---------- metrics (pure) ----------

def test_ranked_documents_keeps_first_appearance_order():
    hits = [{"document_id": 5}, {"document_id": 2}, {"document_id": 5}, {"document_id": 9}, {"document_id": None}]
    assert M.ranked_documents(hits) == [5, 2, 9]


def test_retrieval_metrics_on_known_rankings():
    ranked, rel = [7, 3, 9], {3, 4}
    assert M.hit_rate(ranked, rel) == 1.0 and M.hit_rate([1], rel) == 0.0
    assert M.reciprocal_rank(ranked, rel) == 0.5 and M.reciprocal_rank([1, 2], rel) == 0.0
    assert M.recall(ranked, rel) == 0.5 and M.precision(ranked, rel) == pytest.approx(1 / 3)
    # one relevant doc at rank 2; ideal = two relevant docs at ranks 1 and 2
    assert M.ndcg(ranked, rel) == pytest.approx((1 / math.log2(3)) / (1 + 1 / math.log2(3)))
    assert M.ndcg([3, 4], rel) == 1.0 and M.ndcg([], rel) == 0.0
    assert M.retrieval_metrics([{"document_id": 3}], []) is None   # unlabelled question: no retrieval metrics
    assert M.mean_or_none([None, 1.0, 0.0]) == 0.5 and M.mean_or_none([None]) is None


# ---------- judges ----------

def test_faithfulness_judge_scores_supported_claims():
    llm = TaskLLM(judge_faithfulness={"claims": [{"claim": "Cats purr", "supported": True},
                                                 {"claim": "Dogs bark", "supported": "false"},
                                                 {"claim": "", "supported": True}, "junk"]})
    out = judge_faithfulness(llm, "q", "Cats purr. Dogs bark [1].", [{"content": "Cats purr", "filename": "x.txt"}])
    assert out["score"] == 0.5 and [c["claim"] for c in out["claims"]] == ["Cats purr", "Dogs bark"]
    answer_part = llm.calls[0]["prompt"].split("<answer>")[1]
    assert "[1]" not in answer_part and "Cats purr. Dogs bark." in answer_part   # citation markers are stripped before judging
    with pytest.raises(LLMError):
        judge_faithfulness(TaskLLM(judge_faithfulness={"verdict": "ok"}), "q", "a", [])


def test_faithfulness_judge_drops_claims_copied_from_the_context():
    ctx = [{"content": "Postgres uses an index scan. Sourdough needs flour and water.", "filename": "x.txt"}]
    llm = TaskLLM(judge_faithfulness={"claims": [
        {"claim": "Postgres uses an index scan when few rows are expected", "supported": True},
        {"claim": "Sourdough needs flour and water", "supported": False}]})   # from the context, not the answer
    out = judge_faithfulness(llm, "q", "Postgres uses an index scan when few rows are expected [1].", ctx)
    assert out["score"] == 1.0 and out["ignored"] == 1 and len(out["claims"]) == 1
    only_context = TaskLLM(judge_faithfulness={"claims": [{"claim": "Sourdough needs flour and water", "supported": False}]})
    with pytest.raises(LLMError, match="not in the answer"):
        judge_faithfulness(only_context, "q", "Postgres uses an index scan.", ctx)


def test_faithfulness_judge_corrects_verbatim_misses_and_skips_missing_info_statements():
    ctx = [{"content": "Postgres uses an index scan when the query planner expects few rows.", "filename": "p.txt"}]
    answer = "Postgres uses an index scan when the query planner expects few rows. The cost is not specified in the context."
    llm = TaskLLM(judge_faithfulness={"claims": [
        {"claim": "Postgres uses an index scan when the query planner expects few rows", "supported": False},
        {"claim": "The cost is not specified in the context", "supported": False}]})
    out = judge_faithfulness(llm, "q", answer, ctx)
    assert out["score"] == 1.0 and out["verbatim"] == 1 and out["skipped_meta"] == 1
    assert out["claims"] == [{"claim": "Postgres uses an index scan when the query planner expects few rows",
                              "supported": True, "verbatim": True}]


def test_relevancy_judge_scales_rating_and_rejects_bad_output():
    assert judge_relevancy(TaskLLM(judge_relevancy={"score": 4, "reason": "mostly"}), "q", "a")["score"] == 0.75
    assert judge_relevancy(TaskLLM(judge_relevancy={"score": "5"}), "q", "a")["score"] == 1.0
    for bad in ({"score": 9}, {"score": "high"}, {}):
        with pytest.raises(LLMError):
            judge_relevancy(TaskLLM(judge_relevancy=bad), "q", "a")


def test_mock_llm_supports_the_judges():
    ctx = [{"content": "Postgres uses an index scan when the planner expects few rows.", "filename": "p.txt"}]
    assert judge_faithfulness(MockLLM(), "postgres index", "Postgres uses an index scan [1].", ctx)["score"] == 1.0
    assert 0 <= judge_relevancy(MockLLM(), "postgres index", "Postgres uses an index scan.")["score"] <= 1


# ---------- API ----------

def _dataset(client, h, kb, name="Golden set"):
    r = client.post(f"/api/knowledge-bases/{kb}/eval-datasets", headers=h, json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _question(client, h, ds, question, docs=(), **extra):
    r = client.post(f"/api/eval-datasets/{ds}/questions", headers=h,
                    json={"question": question, "relevant_document_ids": list(docs), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _run(client, h, ds, **body):
    return client.post(f"/api/eval-datasets/{ds}/runs", headers=h, json=body)


def test_dataset_and_question_crud_with_document_validation(client):
    h, kb, ids = _setup(client)
    ds = _dataset(client, h, kb)
    q = _question(client, h, ds, " postgres index planner ", [ids["postgres.txt"]], expected_answer="An index scan.")
    assert q["question"] == "postgres index planner"
    assert q["relevant_documents"] == [{"id": ids["postgres.txt"], "filename": "postgres.txt", "missing": False}]
    # documents must belong to this knowledge base
    bad = client.post(f"/api/eval-datasets/{ds}/questions", headers=h, json={"question": "x", "relevant_document_ids": [999999]})
    assert bad.status_code == 422 and "not in this knowledge base" in bad.text
    # update by filename, case-insensitive
    r = client.put(f"/api/eval-questions/{q['id']}", headers=h, json={"question": "cats", "relevant_filenames": ["CATS.txt"]})
    assert r.status_code == 200 and r.json()["relevant_documents"][0]["filename"] == "cats.txt"
    listed = client.get(f"/api/knowledge-bases/{kb}/eval-datasets", headers=h).json()
    assert listed[0]["question_count"] == 1 and listed[0]["run_count"] == 0
    assert client.delete(f"/api/eval-questions/{q['id']}", headers=h).status_code == 204
    assert client.get(f"/api/eval-datasets/{ds}/questions", headers=h).json() == []
    assert client.patch(f"/api/eval-datasets/{ds}", headers=h, json={"name": "  "}).status_code == 422
    assert client.patch(f"/api/eval-datasets/{ds}", headers=h, json={"name": "Renamed"}).json()["name"] == "Renamed"


def test_import_is_all_or_nothing(client):
    h, kb, _ = _setup(client)
    ds = _dataset(client, h, kb)
    bad = client.post(f"/api/eval-datasets/{ds}/questions/import", headers=h, json={"questions": [
        {"question": "cats", "relevant_filenames": ["cats.txt"]},
        {"question": "ghosts", "relevant_filenames": ["ghosts.txt"]}]})
    assert bad.status_code == 422 and "Question 2" in bad.text
    assert client.get(f"/api/eval-datasets/{ds}/questions", headers=h).json() == []
    ok = client.post(f"/api/eval-datasets/{ds}/questions/import", headers=h, json={"questions": [
        {"question": "cats purr", "relevant_filenames": ["cats.txt"]},
        {"question": "sourdough starter", "relevant_filenames": ["bread.txt"], "expected_answer": "flour"}]})
    assert ok.status_code == 201 and ok.json() == {"imported": 2}


def test_retrieval_only_run_scores_every_question(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(DownLLM())   # a retrieval-only run with no translation needs no LLM
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    _question(client, h, ds, "sourdough starter flour", [ids["bread.txt"], ids["rag.txt"]])
    _question(client, h, ds, "warm sofa", [])   # unlabelled: retrieved but not scored
    r = _run(client, h, ds, name="BM25", config=SPARSE)
    assert r.status_code == 202, r.text
    run = client.get(f"/api/eval-runs/{r.json()['id']}", headers=h).json()
    assert run["status"] == "done" and (run["total"], run["done"]) == (3, 3) and run["name"] == "BM25"
    assert run["config"]["method"] == "sparse" and run["config"]["top_k"] == 3 and "query" not in run["config"]
    first, second, third = run["results"]
    assert first["retrieved"][0]["filename"] == "postgres.txt" and first["retrieval_metrics"]["mrr"] == 1.0
    assert second["retrieval_metrics"]["recall"] == 0.5   # bread found, rag not
    assert third["retrieval_metrics"] is None and third["completed"] is True
    m = run["metrics"]
    assert (m["questions"], m["labelled"], m["errors"]) == (3, 2, 0)
    assert m["hit_rate"] == 1.0 and m["mrr"] == 1.0 and m["recall"] == 0.75
    assert "faithfulness" not in m and m["llm_calls"] == 0


def test_generation_run_adds_llm_judged_metrics_and_abstention_rate(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(TaskLLM(answer=["INSUFFICIENT_CONTEXT", GOOD],   # first question abstains, the second is answered
                    judge_faithfulness={"claims": [{"claim": "Postgres uses an index scan", "supported": True},
                                                   {"claim": "the query planner expects few rows", "supported": False}]},
                    judge_relevancy={"score": 5, "reason": "direct"}))
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "warm sofa cats", [ids["cats.txt"]])
    _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    rid = _run(client, h, ds, include_generation=True, config=SPARSE).json()["id"]
    run = client.get(f"/api/eval-runs/{rid}", headers=h).json()
    abstained, answered = run["results"]
    assert abstained["answer_status"] == "insufficient_context" and abstained["faithfulness"] is None
    # the judge called the second claim unsupported, but the passage states it word for word
    assert answered["answer_status"] == "answered" and answered["faithfulness"] == 1.0
    assert any("word for word" in w for w in answered["judge"]["warnings"])
    assert answered["answer_relevancy"] == 1.0 and answered["judge"]["source"] == "llm"
    assert answered["llm_calls"] == 3   # answer + two judges
    m = run["metrics"]
    assert m["faithfulness"] == 1.0 and m["answer_relevancy"] == 1.0 and m["abstention_rate"] == 0.5
    assert m["judged"] == 1 and m["hit_rate"] == 1.0


def test_judge_failures_are_recorded_not_fatal(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(TaskLLM(answer=GOOD))   # judges unscripted, so they fail like an unavailable provider
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    run = client.get(f"/api/eval-runs/{_run(client, h, ds, include_generation=True, config=SPARSE).json()['id']}",
                     headers=h).json()
    res = run["results"][0]
    assert run["status"] == "done" and res["error"] is None and res["faithfulness"] is None
    assert any("faithfulness judge unavailable" in w for w in res["judge"]["warnings"])
    assert run["metrics"]["faithfulness"] is None


def test_llm_failure_marks_the_question_and_the_run_continues(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(DownLLM())
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    run = client.get(f"/api/eval-runs/{_run(client, h, ds, include_generation=True, config=SPARSE).json()['id']}",
                     headers=h).json()
    assert run["status"] == "done" and "provider down" in run["results"][0]["error"]
    assert run["metrics"]["errors"] == 1 and run["metrics"]["hit_rate"] is None


def test_run_config_is_validated_like_ask(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(DownLLM())
    ds = _dataset(client, h, kb)
    assert _run(client, h, ds, config=SPARSE).status_code == 422   # no questions yet
    _question(client, h, ds, "postgres", [ids["postgres.txt"]])
    r = _run(client, h, ds, config={"top_k": 0})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][:3] == ["body", "config", "top_k"]
    assert _run(client, h, ds, config={"rerank": "no-such-model"}).status_code == 422


def test_cancelled_runs_stop_and_keep_partial_metrics(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(DownLLM())
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    with SessionLocal() as db:   # create a queued run without executing it, then cancel before it starts
        run = EvalRun(dataset_id=ds, kb_id=kb, name="queued", config={**SPARSE}, status="queued", total=1)
        db.add(run)
        db.commit()
        rid = run.id
    assert client.post(f"/api/eval-runs/{rid}/cancel", headers=h).json()["status"] == "cancelled"
    run_evaluation(rid)   # the worker picks it up after cancellation: nothing happens
    assert client.get(f"/api/eval-runs/{rid}", headers=h).json()["status"] == "cancelled"
    assert client.delete(f"/api/eval-runs/{rid}", headers=h).status_code == 204


def test_running_runs_cannot_be_deleted(client, use_llm):
    h, kb, ids = _setup(client)
    ds = _dataset(client, h, kb)
    with SessionLocal() as db:
        run = EvalRun(dataset_id=ds, kb_id=kb, name="busy", config={}, status="running")
        db.add(run)
        db.commit()
        rid = run.id
    assert client.delete(f"/api/eval-runs/{rid}", headers=h).status_code == 409


def test_datasets_runs_and_questions_are_private(client, use_llm):
    h, kb, ids = _setup(client)
    use_llm(DownLLM())
    ds = _dataset(client, h, kb)
    q = _question(client, h, ds, "postgres index planner", [ids["postgres.txt"]])
    rid = _run(client, h, ds, config=SPARSE).json()["id"]
    bob = register_and_login(client, "bob@example.com")
    bob_kb = client.post("/api/knowledge-bases", json={"name": "bob"}, headers=bob).json()["id"]
    assert client.get(f"/api/knowledge-bases/{kb}/eval-datasets", headers=bob).status_code == 404
    assert client.get(f"/api/eval-datasets/{ds}", headers=bob).status_code == 404
    assert client.get(f"/api/eval-datasets/{ds}/questions", headers=bob).status_code == 404
    assert client.put(f"/api/eval-questions/{q['id']}", headers=bob, json={"question": "x"}).status_code == 404
    assert client.get(f"/api/eval-runs/{rid}", headers=bob).status_code == 404
    assert client.post(f"/api/eval-runs/{rid}/cancel", headers=bob).status_code == 404
    # Bob cannot label his questions with Alice's documents
    bob_ds = _dataset(client, bob, bob_kb)
    r = client.post(f"/api/eval-datasets/{bob_ds}/questions", headers=bob,
                    json={"question": "x", "relevant_document_ids": [ids["postgres.txt"]]})
    assert r.status_code == 422


def test_deleted_documents_are_flagged_missing(client):
    h, kb, ids = _setup(client)
    ds = _dataset(client, h, kb)
    _question(client, h, ds, "cats", [ids["cats.txt"]])
    assert client.delete(f"/api/documents/{ids['cats.txt']}", headers=h).status_code == 204
    doc = client.get(f"/api/eval-datasets/{ds}/questions", headers=h).json()[0]["relevant_documents"][0]
    assert doc == {"id": ids["cats.txt"], "filename": None, "missing": True}
