from app.core.config import get_settings
from tests.conftest import register_and_login
from tests.helpers import DownLLM, ScriptedLLM
from tests.test_retrieval import _setup   # four small docs: cats, postgres, rag, bread


def _adv(client, h, kb, **body):
    return client.post(f"/api/knowledge-bases/{kb}/search/advanced", headers=h, json=body)


def _names(r):
    assert r.status_code == 200, r.text
    return [x["filename"] for x in r.json()["hits"]]


def test_strategy_none_equals_plain_search(client):
    h, kb, _ = _setup(client)
    plain = client.post(f"/api/knowledge-bases/{kb}/search", headers=h,
                        json={"query": "postgres index planner", "method": "hybrid", "top_k": 3}).json()["hits"]
    r = _adv(client, h, kb, query="postgres index planner", method="hybrid", top_k=3, strategy="none")
    assert [x["chunk_id"] for x in r.json()["hits"]] == [x["chunk_id"] for x in plain]
    assert r.json()["llm"]["calls"] == 0
    assert r.json()["variants"] == [{"name": "original", "query": "postgres index planner", "hits": 3}]


def test_multi_query_fuses_variants(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"queries": ["postgres index scan", "sourdough bread oven"]}))
    r = _adv(client, h, kb, query="tell me stuff", method="sparse", strategy="multi_query", n=2)
    assert set(_names(r)) == {"postgres.txt", "bread.txt"}
    body = r.json()
    assert [v["name"] for v in body["variants"]] == ["original", "multi_query_1", "multi_query_2"]
    assert [v["hits"] for v in body["variants"]] == [0, 1, 1]
    pg = next(x for x in body["hits"] if x["filename"] == "postgres.txt")
    assert pg["found_by"] == ["multi_query_1"] and "rrf_multi" in pg["scores"]
    stages = [t["stage"] for t in body["trace"]]
    assert "multi_query" in stages and "variant_fusion" in stages
    assert any(t.get("variant") == "multi_query_2" and t["stage"] == "sparse_retrieval" for t in body["trace"])
    assert body["llm"] == {"calls": 1, "prompt_tokens": 10, "completion_tokens": 5}


def test_decompose_retrieves_per_sub_question(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"sub_questions": ["how does postgres use an index", "how do cats behave on a sofa"]}))
    r = _adv(client, h, kb, query="postgres indexes and cats on sofas", method="sparse", strategy="decompose", n=3)
    assert set(_names(r)) == {"postgres.txt", "cats.txt"}
    assert [v["name"] for v in r.json()["variants"]] == ["sub_1", "sub_2"]


def test_hyde_embeds_the_passage_as_a_document(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"passage": "Postgres uses an index scan when the query planner expects few rows."}))
    r = _adv(client, h, kb, query="database speed question", method="dense", strategy="hyde", top_k=2)
    assert _names(r)[0] == "postgres.txt"
    emb = next(t for t in r.json()["trace"] if t["stage"] == "query_embedding")
    assert emb["input"] == "hypothetical_document"


def test_step_back_adds_a_variant(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"step_back": "how do databases store data"}))
    r = _adv(client, h, kb, query="postgres index", method="sparse", strategy="step_back")
    assert _names(r) == ["postgres.txt"]
    assert [v["name"] for v in r.json()["variants"]] == ["original", "step_back"]


def test_rewrite_replaces_the_query(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"rewritten": "cat sleeps on sofa"}))
    r = _adv(client, h, kb, query="umm please tell me about the cat and the sofa???", method="sparse",
             strategy="rewrite")
    assert r.json()["effective_query"] == "cat sleeps on sofa" and _names(r)[0] == "cats.txt"


def test_expand_keeps_original_and_reports_who_found_what(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"queries": ["postgres planner", "btree lookups"]}))
    r = _adv(client, h, kb, query="index", method="sparse", strategy="expand", n=2)
    assert _names(r) == ["postgres.txt"]
    assert r.json()["hits"][0]["found_by"] == ["expand_1", "expand_2", "original"]


def test_auto_routes_by_classification(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"label": "keyword", "reason": "has a code"}))
    body = _adv(client, h, kb, query="E4042", strategy="auto").json()
    assert body["method"] == "sparse" and not any(t["stage"] == "dense_retrieval" for t in body["trace"])
    use_llm(ScriptedLLM({"label": "sql", "reason": "aggregation"}))
    body = _adv(client, h, kb, query="how many documents per month", strategy="auto").json()
    assert body["method"] == "hybrid" and any("sql" in w for w in body["warnings"])


def test_llm_outage_degrades_to_plain_search(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(DownLLM())
    r = _adv(client, h, kb, query="postgres index", method="sparse", strategy="multi_query", self_query=True)
    body = r.json()
    assert _names(r) == ["postgres.txt"] and len(body["warnings"]) == 2
    assert all("provider down" in w for w in body["warnings"]) and body["llm"]["calls"] == 0
    assert any(t.get("error") for t in body["trace"])


def test_advanced_isolation_and_validation(client, use_llm):
    alice, kb, _ = _setup(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    llm = use_llm(ScriptedLLM({"queries": ["x"]}))
    assert _adv(client, bob, kb, query="cat", strategy="multi_query").status_code == 404 and llm.calls == []
    assert _adv(client, alice, kb, query="cat", n=0).status_code == 422
    assert _adv(client, alice, kb, query="cat", strategy="magic").status_code == 422
    assert client.post(f"/api/knowledge-bases/{kb}/search/advanced", json={"query": "x"}).status_code == 401


def test_translate_endpoint_with_mock_provider_and_errors(client, monkeypatch):
    h = register_and_login(client, "a@example.com")
    techniques = ["rewrite", "expand", "multi_query", "decompose", "step_back", "hyde", "classify"]
    r = client.post("/api/query/translate", headers=h,
                    json={"query": "postgres indexes and cats on sofas", "techniques": techniques, "n": 2})
    body = r.json()
    assert r.status_code == 200 and [s["technique"] for s in body["steps"]] == techniques
    assert all(s["llm"]["provider"] == "mock" for s in body["steps"]) and body["usage"]["calls"] == 7
    assert len(next(s for s in body["steps"] if s["technique"] == "expand")["output"]) <= 2
    ok = {"query": "x", "techniques": ["rewrite"]}
    assert client.post("/api/query/translate", json=ok).status_code == 401
    assert client.post("/api/query/translate", headers=h, json={"query": "x", "techniques": ["nope"]}).status_code == 422
    monkeypatch.setattr(get_settings(), "llm_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "llm_api_key", "")
    assert client.post("/api/query/translate", headers=h, json=ok).status_code == 503