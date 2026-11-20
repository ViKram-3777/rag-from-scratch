from app.core.config import get_settings
from tests.conftest import register_and_login

TEXT = ("Retrieval augmented generation combines search with language models. " * 40).encode()


def _kb(client, h, name="kb"):
    return client.post("/api/knowledge-bases", json={"name": name}, headers=h).json()["id"]


def _upload(client, h, kb, name="a.txt", data=TEXT, **form):
    return client.post(f"/api/knowledge-bases/{kb}/documents", headers=h,
                       files={"file": (name, data, "application/octet-stream")}, data=form)


def test_upload_is_processed_into_chunks(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    r = _upload(client, h, kb, chunk_size="300", overlap="50")
    assert r.status_code == 202
    d = client.get(f"/api/documents/{r.json()['id']}", headers=h).json()
    assert d["status"] == "ready" and d["meta"]["file_type"] == "txt"
    chunks = client.get(f"/api/documents/{d['id']}/chunks", headers=h).json()
    assert len(chunks) > 1 and all(len(c["content"]) <= 300 for c in chunks)
    assert d["stats"]["chunk_count"] == len(chunks)


def test_duplicate_extension_and_content_validation(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    assert _upload(client, h, kb).status_code == 202
    assert _upload(client, h, kb, name="copy.txt").status_code == 409          # same bytes
    assert _upload(client, h, kb, name="x.exe", data=b"MZ").status_code == 415
    assert _upload(client, h, kb, name="fake.pdf", data=b"not a pdf").status_code == 422
    assert _upload(client, h, kb, name="b.txt", data=b"x", chunk_size="50").status_code == 422  # config


def test_size_limit(client, monkeypatch):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert _upload(client, h, kb).status_code == 413


def test_unextractable_file_is_marked_failed(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    r = _upload(client, h, kb, name="blank.txt", data=b"   \n  \n")
    d = client.get(f"/api/documents/{r.json()['id']}", headers=h).json()
    assert d["status"] == "failed" and "No extractable text" in d["error"]


def test_reindex_with_new_config_and_delete(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    doc_id = _upload(client, h, kb, chunk_size="300", overlap="50").json()["id"]
    n1 = len(client.get(f"/api/documents/{doc_id}/chunks", headers=h).json())
    r = client.post(f"/api/documents/{doc_id}/reindex", headers=h,
                    json={"strategy": "fixed", "chunk_size": 900, "overlap": 0})
    assert r.status_code == 202
    n2 = len(client.get(f"/api/documents/{doc_id}/chunks", headers=h).json())
    assert n2 < n1
    assert client.delete(f"/api/documents/{doc_id}", headers=h).status_code == 204
    assert client.get(f"/api/documents/{doc_id}", headers=h).status_code == 404


def test_parent_child_upload_links_children_to_parents(client):
    h = register_and_login(client, "a@example.com")
    kb = _kb(client, h)
    doc_id = _upload(client, h, kb, strategy="parent_child", chunk_size="200", overlap="20",
                     parent_size="800").json()["id"]
    chunks = client.get(f"/api/documents/{doc_id}/chunks?limit=500", headers=h).json()
    parent_ids = {c["id"] for c in chunks if c["level"] == "parent"}
    kids = [c for c in chunks if c["level"] == "child"]
    assert parent_ids and kids and all(c["parent_chunk_id"] in parent_ids for c in kids)


def test_document_isolation_between_users(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    kb = _kb(client, alice)
    doc_id = _upload(client, alice, kb).json()["id"]
    assert client.get(f"/api/documents/{doc_id}", headers=bob).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/chunks", headers=bob).status_code == 404
    assert client.post(f"/api/documents/{doc_id}/reindex", headers=bob).status_code == 404
    assert client.delete(f"/api/documents/{doc_id}", headers=bob).status_code == 404
    assert client.get(f"/api/knowledge-bases/{kb}/documents", headers=bob).status_code == 404
    assert _upload(client, bob, kb, name="evil.txt", data=b"hello there").status_code == 404
    assert client.get(f"/api/documents/{doc_id}", headers=alice).status_code == 200


def test_chunking_preview_compares_strategies(client):
    h = register_and_login(client, "a@example.com")
    text = TEXT.decode()
    r = client.post("/api/chunking/preview", headers=h, json={"text": text, "configs": [
        {"strategy": "fixed", "chunk_size": 300, "overlap": 0},
        {"strategy": "recursive", "chunk_size": 300, "overlap": 50},
        {"strategy": "semantic", "chunk_size": 300, "overlap": 0},
    ]})
    assert r.status_code == 200
    res = r.json()["results"]
    assert len(res) == 3 and all(x["chunk_count"] > 0 and x["max_chars"] <= 300 for x in res)
    assert client.post("/api/chunking/preview", json={"text": "x", "configs": []}).status_code == 401