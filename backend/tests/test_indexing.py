import pytest
from sqlalchemy import create_engine, text 

from app.core.config import get_settings
from app.embeddings.hashing import HashingEmbedder
from app.embeddings.registry import CATALOG, ModelSpec
from tests.conftest import register_and_login

VARIED = " ".join(f"Sentence {i} discusses topic {i % 9} in some detail." for i in range(200)).encode()


def _kb(client, h, name="kb"):
    return client.post("/api/knowledge-bases", json={"name": name}, headers=h).json()["id"]


def _upload(client, h, kb, name="a.txt", data=VARIED, **form):
    r = client.post(f"/api/knowledge-bases/{kb}/documents", headers=h,
                    files={"file": (name, data, "application/octet-stream")}, data=form)
    assert r.status_code == 202, r.text
    return r.json()["id"]


def _jobs(client, h, kb):
    return client.get(f"/api/knowledge-bases/{kb}/embedding-jobs", headers=h).json()


def _stats(client, h, kb):
    return client.get(f"/api/knowledge-bases/{kb}/index-stats", headers=h).json()


def _hnsw_indexes():
    eng = create_engine(get_settings().database_url)
    with eng.connect() as c:
        return {r[0] for r in c.execute(text(
            "select indexname from pg_indexes where indexname like 'ix_chunk_emb_hnsw_m%'"))}


class GatedEmbedder(HashingEmbedder):
    """Succeeds on the first call, then fails until healed (simulates an outage mid-job)."""
    def __init__(self):
        super().__init__()
        self.calls, self.healed = 0, False

    def embed(self, texts):
        self.calls += 1
        if self.calls > 1 and not self.healed:
            raise RuntimeError("model server down")
        return super().embed(texts)


class FlakyEmbedder(HashingEmbedder):
    def __init__(self, fail_first):
        super().__init__()
        self.fail_first, self.calls = fail_first, 0

    def embed(self, texts):
        self.calls += 1
        if self.calls <= self.fail_first:
            raise RuntimeError("transient")
        return super().embed(texts)


def test_upload_embeds_chunks_and_creates_hnsw_index(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    doc = _upload(client, h, kb, chunk_size="300", overlap="50")
    chunks = client.get(f"/api/documents/{doc}/chunks?limit=500", headers=h).json()
    job = _jobs(client, h, kb)[0]
    assert job["status"] == "done" and job["model"] == "hashing-bow"
    assert job["chunks_total"] == job["chunks_done"] == job["chunks_new"] == len(chunks)
    stats = _stats(client, h, kb)["models"][0]
    assert stats["embedded_chunks"] == len(chunks) and stats["dim"] == 256 and stats["vector_bytes"] > 0
    assert len(_hnsw_indexes()) == 1


def test_parent_child_embeds_only_children(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    doc = _upload(client, h, kb, strategy="parent_child", chunk_size="200", overlap="20", parent_size="800")
    chunks = client.get(f"/api/documents/{doc}/chunks?limit=500", headers=h).json()
    children = [c for c in chunks if c["level"] == "child"]
    assert _stats(client, h, kb)["models"][0]["embedded_chunks"] == len(children) < len(chunks)


def test_reindex_reuses_unchanged_embeddings(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    cfg = {"strategy": "recursive", "chunk_size": 300, "overlap": 50}
    doc = _upload(client, h, kb, chunk_size="300", overlap="50")
    n = _stats(client, h, kb)["models"][0]["embedded_chunks"]

    assert client.post(f"/api/documents/{doc}/reindex", headers=h, json=cfg).status_code == 202
    latest = _jobs(client, h, kb)[-1]
    assert latest["status"] == "done" and latest["chunks_total"] == n and latest["chunks_new"] == 0
    assert _stats(client, h, kb)["models"][0]["embedded_chunks"] == n

    client.post(f"/api/documents/{doc}/reindex", headers=h, json={"strategy": "fixed", "chunk_size": 500, "overlap": 0})
    assert _jobs(client, h, kb)[-1]["chunks_new"] > 0


def test_transient_embedding_failure_is_retried(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "embedding_retry_base_delay", 0.0)
    monkeypatch.setattr("app.indexing.jobs.get_embedder", lambda name: FlakyEmbedder(fail_first=2))
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    _upload(client, h, kb, chunk_size="300", overlap="50")
    job = _jobs(client, h, kb)[0]
    assert job["status"] == "done" and job["attempts"] == 1 and job["chunks_done"] == job["chunks_total"]


def test_failed_job_keeps_progress_and_can_be_retried(client, monkeypatch):
    emb = GatedEmbedder()
    monkeypatch.setattr(get_settings(), "embedding_retry_base_delay", 0.0)
    monkeypatch.setattr(get_settings(), "embedding_batch_size", 2)
    monkeypatch.setattr("app.indexing.jobs.get_embedder", lambda name: emb)
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    _upload(client, h, kb, chunk_size="300", overlap="50")
    job = _jobs(client, h, kb)[0]
    assert job["status"] == "failed" and "model server down" in job["error"]
    assert job["chunks_done"] == 2 and job["chunks_total"] > 2     # first batch survived

    emb.healed = True
    r = client.post(f"/api/embedding-jobs/{job['id']}/retry", headers=h)
    assert r.status_code == 202
    job = client.get(f"/api/embedding-jobs/{job['id']}", headers=h).json()
    assert job["status"] == "done" and job["attempts"] == 2 and job["chunks_done"] == job["chunks_total"]
    assert client.post(f"/api/embedding-jobs/{job['id']}/retry", headers=h).status_code == 409


def test_second_model_with_different_dimension(client, monkeypatch):
    monkeypatch.setitem(CATALOG, "hashing-64", ModelSpec("hashing-64", "hashing", None, 64, description="test"))
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    _upload(client, h, kb, chunk_size="300", overlap="50")
    r = client.post(f"/api/knowledge-bases/{kb}/embed", headers=h, json={"model": "hashing-64"})
    assert r.status_code == 202 and r.json()[0]["status"] == "done"
    models = {m["model"]: m for m in _stats(client, h, kb)["models"]}
    assert models["hashing-bow"]["dim"] == 256 and models["hashing-64"]["dim"] == 64
    assert models["hashing-bow"]["embedded_chunks"] == models["hashing-64"]["embedded_chunks"]
    per_vec = lambda m: m["vector_bytes"] / m["embedded_chunks"]
    assert per_vec(models["hashing-bow"]) > per_vec(models["hashing-64"])
    assert len(_hnsw_indexes()) == 2
    # nothing left to embed: a second request creates no new jobs
    assert client.post(f"/api/knowledge-bases/{kb}/embed", headers=h, json={"model": "hashing-64"}).json() == []


def test_embedding_isolation(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    kb = _kb(client, alice)
    _upload(client, alice, kb)
    job_id = _jobs(client, alice, kb)[0]["id"]
    assert client.get(f"/api/knowledge-bases/{kb}/embedding-jobs", headers=bob).status_code == 404
    assert client.get(f"/api/knowledge-bases/{kb}/index-stats", headers=bob).status_code == 404
    assert client.post(f"/api/knowledge-bases/{kb}/embed", headers=bob, json={"model": "hashing-bow"}).status_code == 404
    assert client.get(f"/api/embedding-jobs/{job_id}", headers=bob).status_code == 404
    assert client.post(f"/api/embedding-jobs/{job_id}/retry", headers=bob).status_code == 404


def test_unknown_model_rejected_and_catalog_listed(client):
    h = register_and_login(client, "a@example.com")
    assert client.post("/api/knowledge-bases", headers=h,
                       json={"name": "x", "embedding_model": "nope"}).status_code == 422
    names = {m["name"] for m in client.get("/api/embedding-models", headers=h).json()}
    assert {"hashing-bow", "bge-small-en-v1.5", "bge-base-en-v1.5"} <= names
    kb = _kb(client, h)
    assert client.post(f"/api/knowledge-bases/{kb}/embed", headers=h, json={"model": "nope"}).status_code == 422


def test_benchmark_reports_dimensions_and_latency(client):
    h = register_and_login(client, "a@example.com")
    r = client.post("/api/embeddings/benchmark", headers=h,
                    json={"texts": ["a cat sat", "a dog ran"], "models": ["hashing-bow"]})
    res = r.json()["results"][0]
    assert r.status_code == 200 and res["dim"] == 256 and res["pgvector_bytes_per_vector"] == 1032
    assert res["embed_ms"] >= 0


def test_delete_document_removes_embeddings(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    doc = _upload(client, h, kb)
    assert _stats(client, h, kb)["models"]
    assert client.delete(f"/api/documents/{doc}", headers=h).status_code == 204
    assert _stats(client, h, kb)["models"] == []