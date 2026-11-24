from app.database.session import SessionLocal
from app.retrieval.context import build_context, covered_fraction, jaccard, stitch
from tests.conftest import register_and_login

TEXT = " ".join(f"Item {i} is about topic {i}." for i in range(80))


def _kb(client, email="a@example.com"):
    h = register_and_login(client, email)
    return h, client.post("/api/knowledge-bases", json={"name": "kb"}, headers=h).json()["id"]


def _upload(client, h, kb, name, data, **form):
    r = client.post(f"/api/knowledge-bases/{kb}/documents", headers=h,
                    files={"file": (name, data.encode() if isinstance(data, str) else data, "application/octet-stream")},
                    data=form)
    assert r.status_code == 202, r.text
    return r.json()["id"]


def _adv(client, h, kb, **body):
    r = client.post(f"/api/knowledge-bases/{kb}/search/advanced", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_stitch_uses_offsets_so_overlap_is_not_repeated():
    t = "abcdefghijklmnopqrstuvwxyz"
    row = lambda i, s, e: {"id": i, "start_char": s, "end_char": e, "content": t[s:e]}  # noqa: E731
    assert stitch([row(1, 0, 10), row(2, 6, 16), row(3, 16, 20)]) == (t[0:20], 0, 20)
    assert stitch([row(3, 16, 20), row(1, 0, 10)])[0] == t[0:10] + "\n" + t[16:20]   # gap
    assert stitch([row(2, 2, 5), row(1, 0, 10)])[0] == t[0:10]                          # contained row ignored


def test_coverage_and_jaccard_helpers():
    assert covered_fraction([(0, 10), (5, 20)], 0, 30) == 20 / 30
    assert covered_fraction([], 0, 10) == 0.0 and covered_fraction([(0, 10)], 2, 8) == 1.0
    assert jaccard({"a", "b"}, {"b", "c"}) == 1 / 3 and jaccard(set(), {"a"}) == 0.0


def test_parent_expansion(client):
    h, kb = _kb(client)
    _upload(client, h, kb, "items.txt", TEXT, strategy="parent_child", chunk_size="200", overlap="20", parent_size="800")
    body = _adv(client, h, kb, query="17", method="sparse", top_k=3, contextual={"expand_parents": True})
    hit, block = body["hits"][0], body["context_blocks"][0]
    assert hit["level"] == "child" and "17" in hit["content"]
    assert hit["chunk_id"] in block["matched_chunk_ids"] and block["expanded"] == ["parent"]
    assert len(block["content"]) > len(hit["content"]) and hit["content"] in block["content"]
    assert block["start_char"] <= hit["start_char"] and block["end_char"] >= hit["end_char"]
    raw = _adv(client, h, kb, query="17", method="sparse", top_k=3, contextual={"expand_parents": False})
    assert raw["context_blocks"][0]["expanded"] == [] and raw["context_blocks"][0]["content"] == raw["hits"][0]["content"]


def test_neighbour_window_stitches_exact_source_text(client):
    h, kb = _kb(client)
    _upload(client, h, kb, "items.txt", TEXT, strategy="fixed", chunk_size="300", overlap="50")
    body = _adv(client, h, kb, query="17", method="sparse", top_k=1,
                contextual={"expand_parents": False, "window": 1})
    hit, block = body["hits"][0], body["context_blocks"][0]
    assert block["expanded"] == ["neighbours"] and len(block["chunk_ids"]) >= 2
    assert block["content"] == TEXT[block["start_char"]:block["end_char"]]   # no repeated overlap, no gaps
    assert block["start_char"] <= hit["start_char"] and block["end_char"] >= hit["end_char"]
    assert block["chars"] == len(block["content"]) > len(hit["content"])


def test_dedupe_drops_near_duplicate_hits(client):
    h, kb = _kb(client)
    words = " ".join(f"alpha{i}" for i in range(40))
    _upload(client, h, kb, "a.txt", words)
    _upload(client, h, kb, "b.txt", words + " extra1 extra2")
    on = _adv(client, h, kb, query="alpha1 alpha2", method="sparse", top_k=3, contextual={"dedupe": True})
    assert len(on["hits"]) == 2 and len(on["context_blocks"]) == 1
    assert [d["reason"] for d in on["context_dropped"]] == ["near_duplicate"]
    off = _adv(client, h, kb, query="alpha1 alpha2", method="sparse", top_k=3, contextual={"dedupe": False})
    assert len(off["context_blocks"]) == 2 and off["context_dropped"] == []


def test_build_context_never_returns_another_users_chunks(client):
    alice, kb = _kb(client, "alice@example.com")
    _upload(client, alice, kb, "a.txt", "cats purr softly on warm sofas")
    hit = _adv(client, alice, kb, query="cats", method="sparse")["hits"][0]
    me = client.get("/api/auth/me", headers=alice).json()["id"]
    with SessionLocal() as db:
        kw = dict(kb_id=kb, hits=[hit])
        assert len(build_context(db, user_id=me, **kw)["blocks"]) == 1
        assert build_context(db, user_id=me + 1000, **kw) == {"blocks": [], "dropped": []}