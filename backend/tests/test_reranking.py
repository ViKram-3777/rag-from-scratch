import pytest

from app.reranking.registry import CATALOG, CrossEncoderReranker, LexicalOverlapReranker, get_reranker
from app.reranking.service import rerank_hits, spearman
from tests.conftest import register_and_login
from tests.test_retrieval import _setup


class LenReranker:
    """Test double that prefers shorter passages."""
    name = "len-test"

    def score(self, query, texts):
        return [-float(len(t)) for t in texts]


class BoomReranker:
    name = "boom"

    def score(self, query, texts):
        raise RuntimeError("model download failed")


def _hits(*items):
    return [{"chunk_id": i, "content": c, "scores": {"dense": 0.5}, "rank": n}
            for n, (i, c) in enumerate(items, start=1)]


def _adv(client, h, kb, **body):
    return client.post(f"/api/knowledge-bases/{kb}/search/advanced", headers=h, json=body)


def test_spearman():
    assert spearman([1, 2, 3], [1, 2, 3]) == 1.0
    assert spearman([1, 2, 3], [3, 2, 1]) == -1.0
    assert spearman([1], [1]) is None


def test_rerank_hits_reorders_annotates_and_does_not_mutate():
    hits = _hits((1, "long long long text"), (2, "mid text"), (3, "tiny"))
    out, s = rerank_hits(LenReranker(), "q", hits, 10)
    assert [h["chunk_id"] for h in out] == [3, 2, 1]
    assert (out[0]["rank_before"], out[0]["rank_after"], out[0]["rank_change"]) == (3, 1, 2)
    assert out[0]["scores"] == {"dense": 0.5, "rerank": -4.0}
    assert s["top1_changed"] and s["moved_up"] == 1 and s["moved_down"] == 1
    assert s["spearman"] == pytest.approx(-1.0) and s["model"] == "len-test"
    assert hits[0]["chunk_id"] == 1 and "rerank" not in hits[0]["scores"]


def test_rerank_top_n_and_stable_ties():
    hits = _hits((1, "aaaa"), (2, "bbbb"), (3, "c"))
    out, _ = rerank_hits(LenReranker(), "q", hits, 2)
    assert [h["chunk_id"] for h in out] == [1, 2]            # equal scores keep retrieval order; hit 3 not scored
    out, s = rerank_hits(LenReranker(), "q", [], 5)
    assert out == [] and s["top1_changed"] is False


def test_lexical_overlap_reranker():
    scores = LexicalOverlapReranker().score("postgres index", ["postgres index scan", "postgres only", "nothing"])
    assert scores == [1.0, 0.5, 0.0]


def test_catalog_and_lazy_cross_encoder():
    assert {"lexical-overlap", "ms-marco-MiniLM-L-6-v2", "bge-reranker-base"} <= set(CATALOG)
    assert CrossEncoderReranker("x", "some/model")._model is None   # nothing downloaded or imported
    with pytest.raises(ValueError):
        get_reranker("nope")


def test_rerank_in_advanced_search_reorders_and_reports(client, monkeypatch):
    monkeypatch.setattr("app.query_translation.pipeline.get_reranker", lambda name: LenReranker())
    h, kb, _ = _setup(client)
    r = _adv(client, h, kb, query="cat postgres bread index", method="hybrid", top_k=4, rerank="lexical-overlap")
    body = r.json()
    assert r.status_code == 200 and len(body["hits"]) == 4
    lengths = [len(x["content"]) for x in body["hits"]]
    assert lengths == sorted(lengths)                               # shortest first
    assert [x["rank"] for x in body["hits"]] == [1, 2, 3, 4]
    assert all({"rank_before", "rank_after", "rank_change"} <= set(x) and "rerank" in x["scores"] for x in body["hits"])
    assert body["rerank"]["model"] == "len-test" and body["rerank"]["candidates"] == 4
    assert any(t["stage"] == "rerank" for t in body["trace"])


def test_rerank_with_the_real_lexical_reranker(client):
    h, kb, _ = _setup(client)
    body = _adv(client, h, kb, query="postgres index planner", method="sparse", top_k=3,
                rerank="lexical-overlap").json()
    assert body["hits"][0]["filename"] == "postgres.txt" and body["hits"][0]["scores"]["rerank"] == 1.0


def test_rerank_failure_degrades_gracefully(client, monkeypatch):
    monkeypatch.setattr("app.query_translation.pipeline.get_reranker", lambda name: BoomReranker())
    h, kb, _ = _setup(client)
    plain = _adv(client, h, kb, query="postgres index", method="sparse", top_k=2).json()["hits"]
    r = _adv(client, h, kb, query="postgres index", method="sparse", top_k=2, rerank="lexical-overlap")
    body = r.json()
    assert r.status_code == 200 and body["rerank"] is None
    assert [x["chunk_id"] for x in body["hits"]] == [x["chunk_id"] for x in plain]
    assert any("rerank skipped" in w and "model download failed" in w for w in body["warnings"])


def test_rerank_validation_and_model_listing(client):
    h, kb, _ = _setup(client)
    assert _adv(client, h, kb, query="x", rerank="nope").status_code == 422
    assert _adv(client, h, kb, query="x", rerank="lexical-overlap", rerank_top_n=0).status_code == 422
    names = {m["name"] for m in client.get("/api/rerank-models", headers=h).json()}
    assert {"lexical-overlap", "ms-marco-MiniLM-L-6-v2"} <= names
    assert client.get("/api/rerank-models").status_code == 401