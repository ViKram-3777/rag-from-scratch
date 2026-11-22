import math
from collections import Counter

from sqlalchemy import func, select, text

from app.database.session import SessionLocal
from app.embeddings.hashing import HashingEmbedder
from app.models.document import DocumentChunk
from app.models.indexing import EmbeddingModel
from app.models.sparse import ChunkTerm
from app.retrieval.dense import run_dense
from app.retrieval.sparse import bm25_search
from app.retrieval.tokenizer import tokenize
from tests.conftest import register_and_login

DOCS = {
    "cats.txt": b"The cat sleeps on the warm sofa. Cats purr when they are happy and relaxed.",
    "postgres.txt": b"Postgres uses an index scan when the query planner expects few rows. A btree index speeds up lookups.",
    "rag.txt": b"Retrieval augmented generation retrieves document chunks and feeds them to a language model.",
    "bread.txt": b"Sourdough bread needs a starter, flour, water and salt. Bake the loaf in a hot oven.",
}


def _setup(client, email="a@example.com", name="kb", docs=DOCS):
    h = register_and_login(client, email)
    kb = client.post("/api/knowledge-bases", json={"name": name}, headers=h).json()["id"]
    ids = {}
    for fname, data in docs.items():
        r = client.post(f"/api/knowledge-bases/{kb}/documents", headers=h,
                        files={"file": (fname, data, "application/octet-stream")})
        assert r.status_code == 202, r.text
        ids[fname] = r.json()["id"]
    return h, kb, ids


def _search(client, h, kb, **body):
    return client.post(f"/api/knowledge-bases/{kb}/search", headers=h, json=body)


def _names(resp):
    assert resp.status_code == 200, resp.text
    return [x["filename"] for x in resp.json()["hits"]]


def test_ingestion_populates_term_index(client):
    h, kb, _ = _setup(client)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ChunkTerm)) > 20
        assert db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.token_len == 0)) == 0


def _bm25_reference(chunks: dict[int, str], query: str, k1=1.5, b=0.75) -> dict[int, float]:
    toks = {cid: tokenize(t) for cid, t in chunks.items()}
    lens = {cid: max(1, len(t)) for cid, t in toks.items()}
    n, avgdl = len(chunks), sum(lens.values()) / len(chunks)
    scores = {}
    for cid, t in toks.items():
        tf, s = Counter(t), 0.0
        for term in set(tokenize(query)):
            if tf[term] == 0:
                continue
            df = sum(1 for tt in toks.values() if term in tt)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            s += idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * lens[cid] / avgdl))
        if s > 0:
            scores[cid] = s
    return scores


def test_bm25_matches_reference_implementation(client):
    h, kb, ids = _setup(client)
    chunks = {}
    for doc_id in ids.values():
        for c in client.get(f"/api/documents/{doc_id}/chunks", headers=h).json():
            chunks[c["id"]] = c["content"]
    query = "index scan planner cat"
    expected = _bm25_reference(chunks, query)
    resp = _search(client, h, kb, query=query, method="sparse", top_k=10)
    got = {x["chunk_id"]: x["scores"]["bm25"] for x in resp.json()["hits"]}
    assert set(got) == set(expected) and expected
    for cid, score in expected.items():
        assert abs(got[cid] - score) < 1e-5
    assert [x["chunk_id"] for x in resp.json()["hits"]] == sorted(expected, key=lambda c: -expected[c])
    assert "index" in resp.json()["hits"][0]["matched_terms"]


def test_dense_ranks_most_similar_chunk_first(client):
    h, kb, _ = _setup(client)
    resp = _search(client, h, kb, query="the cat sleeps on the warm sofa", method="dense", top_k=4)
    assert _names(resp)[0] == "cats.txt"
    hits = resp.json()["hits"]
    assert [x["rank"] for x in hits] == [1, 2, 3, 4] and hits[0]["scores"]["dense"] > hits[-1]["scores"]["dense"]
    assert [s["stage"] for s in resp.json()["trace"]] == ["query_embedding", "dense_retrieval"]


def test_exact_and_ann_agree_and_explain_shows_hnsw(client):
    h, kb, _ = _setup(client)
    q = "postgres index query planner"
    exact = _search(client, h, kb, query=q, method="dense", top_k=3, search_mode="exact", explain=True).json()
    ann = _search(client, h, kb, query=q, method="dense", top_k=3, search_mode="ann", explain=True).json()
    assert [x["chunk_id"] for x in exact["hits"]] == [x["chunk_id"] for x in ann["hits"]]
    plan_exact = next(s for s in exact["trace"] if s["stage"] == "dense_retrieval")["plan"]
    plan_ann = next(s for s in ann["trace"] if s["stage"] == "dense_retrieval")["plan"]
    assert not any("hnsw" in line.lower() for line in plan_exact)
    assert any("hnsw" in line.lower() for line in plan_ann), plan_ann


def test_hybrid_fuses_both_rankings(client):
    h, kb, _ = _setup(client)
    top = _search(client, h, kb, query="postgres index planner", method="hybrid", top_k=3).json()["hits"][0]
    assert top["filename"] == "postgres.txt" and top["ranks"] == {"dense": 1, "sparse": 1}
    assert abs(top["scores"]["rrf"] - 2 / 61) < 1e-5 and {"dense", "bm25", "rrf"} <= set(top["scores"])
    both = _names(_search(client, h, kb, query="cat index", method="hybrid", top_k=3))
    assert {"cats.txt", "postgres.txt"} <= set(both)


def test_compare_returns_all_methods_and_overlap(client):
    h, kb, _ = _setup(client)
    r = client.post(f"/api/knowledge-bases/{kb}/search/compare", headers=h,
                    json={"query": "postgres index planner", "top_k": 3})
    body = r.json()
    assert r.status_code == 200 and set(body["results"]) == {"dense", "sparse", "hybrid"}
    assert 0 <= body["overlap"]["dense_sparse_jaccard"] <= 1
    assert {s["stage"] for s in body["trace"]} >= {"dense_retrieval", "sparse_retrieval", "fusion"}


def test_metadata_filters(client):
    docs = {"cats.txt": DOCS["cats.txt"],
            "guide.md": b"# Alpha Guide\n\nThis guide explains how the cat uses the index."}
    h, kb, ids = _setup(client, docs=docs)
    for method in ("dense", "sparse", "hybrid"):
        only_md = _search(client, h, kb, query="cat index", method=method, filters={"file_types": ["md"]})
        assert set(_names(only_md)) == {"guide.md"}
        by_title = _search(client, h, kb, query="cat", method=method, filters={"meta": {"title": "alpha guide"}})
        assert set(_names(by_title)) == {"guide.md"}
        by_id = _search(client, h, kb, query="cat", method=method, filters={"document_ids": [ids["cats.txt"]]})
        assert set(_names(by_id)) == {"cats.txt"}
        assert _names(_search(client, h, kb, query="cat", method=method, filters={"file_types": ["pdf"]})) == []
        assert _names(_search(client, h, kb, query="cat", method=method,
                              filters={"uploaded_after": "2999-01-01T00:00:00Z"})) == []


def test_sparse_backfill_for_chunks_without_terms(client):
    h, kb, _ = _setup(client)
    with SessionLocal() as db:   # simulate chunks indexed before Phase 4
        db.execute(text("DELETE FROM chunk_terms"))
        db.execute(text("UPDATE document_chunks SET token_len = 0"))
        db.commit()
    resp = _search(client, h, kb, query="postgres", method="sparse")
    assert _names(resp) == ["postgres.txt"]
    assert next(s for s in resp.json()["trace"] if s["stage"] == "sparse_retrieval")["backfilled_chunks"] == 4


def test_search_isolation_between_users(client):
    alice, kb_a, ids_a = _setup(client, "alice@example.com", "kb")
    bob, kb_b, ids_b = _setup(client, "bob@example.com", "kb")
    for path in ("search", "search/compare"):
        r = client.post(f"/api/knowledge-bases/{kb_a}/{path}", headers=bob, json={"query": "cat"})
        assert r.status_code == 404
    for method in ("dense", "sparse", "hybrid"):
        hits = _search(client, bob, kb_b, query="cat sofa index", method=method, top_k=10).json()["hits"]
        assert hits and {x["document_id"] for x in hits} <= set(ids_b.values())
    # SQL-level defence in depth: the queries themselves refuse a non-owner, bypassing the API gate
    me = client.get("/api/auth/me", headers=alice).json()["id"]
    with SessionLocal() as db:
        model = db.scalar(select(EmbeddingModel))
        q = HashingEmbedder().embed_query("cat sofa")
        kw = dict(model=model, kb_id=kb_a, qvec=q, limit=5, filter_sql=None, filter_params={}, mode="exact")
        assert run_dense(db, user_id=me, **kw)[0] and run_dense(db, user_id=me + 1000, **kw)[0] == []
        assert bm25_search(db, kb_id=kb_a, user_id=me, terms=["cat"], limit=5, k1=1.5, b=0.75)
        assert bm25_search(db, kb_id=kb_a, user_id=me + 1000, terms=["cat"], limit=5, k1=1.5, b=0.75) == []


def test_search_validation_and_missing_vectors(client):
    h, kb, _ = _setup(client)
    assert _search(client, h, kb, query="", method="dense").status_code == 422
    assert _search(client, h, kb, query="x", top_k=10, candidate_k=5).status_code == 422
    assert _search(client, h, kb, query="x", method="magic").status_code == 422
    assert _search(client, h, kb, query="x", model="nope").status_code == 422
    r = _search(client, h, kb, query="x", method="dense", model="bge-small-en-v1.5")   # not embedded in this KB
    assert r.status_code == 409 and "embed" in r.json()["detail"]
    assert _search(client, h, kb, query="postgres", method="sparse", model="bge-small-en-v1.5").status_code == 200
    stop = _search(client, h, kb, query="the of and", method="sparse")
    assert stop.status_code == 200 and stop.json()["hits"] == []
    assert client.post(f"/api/knowledge-bases/{kb}/search", json={"query": "x"}).status_code == 401