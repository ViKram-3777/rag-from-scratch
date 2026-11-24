import io
from datetime import date, datetime, timezone

from docx import Document as DocxDocument

from app.query_translation.self_query import validate_self_query
from tests.conftest import register_and_login
from tests.helpers import ScriptedLLM


def _docx(text, author, created):
    d = DocxDocument()
    d.add_paragraph(text)
    d.core_properties.author, d.core_properties.created = author, created
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


FILES = {
    "report_ada.docx": _docx("Retrieval augmented generation retrieves document chunks for language models.",
                             "Ada Lovelace", datetime(2020, 5, 1, 12, 0)),
    "notes_bob.docx": _docx("Retrieval of notes about bread and cats.", "Bob", datetime(2023, 2, 10, 9, 30)),
    "guide.md": b"# Alpha Guide\n\nA short guide about sourdough baking.",
}
SCHEMA = {"file_types": ["docx", "md"], "doc_classes": ["general", "technical"],
          "meta": {"author": {"values": ["Ada Lovelace", "Bob"], "complete": True},
                   "title": {"values": ["Alpha Guide"], "complete": False}},
          "created_date": {"min": "2020-05-01", "max": "2023-02-10"}, "uploaded": None}


def _setup(client):
    h = register_and_login(client, "a@example.com")
    kb = client.post("/api/knowledge-bases", json={"name": "kb"}, headers=h).json()["id"]
    ids = {}
    for name, data in FILES.items():
        r = client.post(f"/api/knowledge-bases/{kb}/documents", headers=h,
                        files={"file": (name, data, "application/octet-stream")})
        assert r.status_code == 202, r.text
        ids[name] = r.json()["id"]
    return h, kb, ids


def _self_query(client, h, kb, q="retrieval papers by Ada before 2022"):
    return client.post(f"/api/knowledge-bases/{kb}/query/self-query", headers=h, json={"query": q})


def test_docx_author_and_created_date_are_extracted(client):
    h, kb, ids = _setup(client)
    meta = client.get(f"/api/documents/{ids['report_ada.docx']}", headers=h).json()["meta"]
    assert meta["author"] == "Ada Lovelace" and meta["created_date"] == "2020-05-01"
    assert "created_date" not in client.get(f"/api/documents/{ids['guide.md']}", headers=h).json()["meta"]


def test_validate_drops_values_not_in_the_knowledge_base():
    raw = {"query": "retrieval", "filters": {
        "file_types": ["DOCX", ".pdf"], "doc_classes": ["legal"],
        "meta": {"Author": "ada lovelace", "publisher": "X", "title": "Whatever"},
        "created_after": "2021-01-01", "created_before": "not-a-date"}}
    q, f, w = validate_self_query(raw, SCHEMA, "orig")
    assert q == "retrieval" and f.file_types == ["docx"] and f.doc_classes is None
    assert f.meta == {"author": "Ada Lovelace", "title": "Whatever"}
    assert f.created_after == date(2021, 1, 1) and f.created_before is None
    assert len(w) == 4
    q, f, w = validate_self_query({"query": "x", "filters": {"meta": {"author": "Charlie"}}}, SCHEMA, "o")
    assert f is None and "Charlie" in w[0]


def test_validate_dates_and_empty_results():
    q, f, w = validate_self_query({"query": "", "filters": {"created_after": "2023-01-01",
                                                            "created_before": "2021-01-01"}}, SCHEMA, "orig query")
    assert q == "orig query" and f is None and len(w) == 1 and "after" in w[0]
    q, f, w = validate_self_query({"query": "x", "filters": {"uploaded_after": "2024-01-01T00:00:00Z"}}, SCHEMA, "o")
    assert f.uploaded_after == datetime(2024, 1, 1, tzinfo=timezone.utc) and w == []
    q, f, w = validate_self_query({"query": "x", "filters": [1, 2]}, SCHEMA, "o")
    assert f is None and len(w) == 1
    assert validate_self_query("garbage", SCHEMA, "orig") == ("orig", None, [])


def test_self_query_endpoint_returns_schema_and_validated_filters(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM({"query": "retrieval", "filters": {
        "meta": {"author": "ada lovelace"}, "created_before": "2021-12-31", "file_types": ["docx"]}}))
    r = _self_query(client, h, kb)
    body = r.json()
    assert r.status_code == 200 and body["query"] == "retrieval" and body["warnings"] == []
    assert body["filters"] == {"file_types": ["docx"], "meta": {"author": "Ada Lovelace"},
                               "created_before": "2021-12-31"}
    sch = body["schema"]
    assert sch["file_types"] == ["docx", "md"]
    assert sch["meta"]["author"] == {"values": ["Ada Lovelace", "Bob"], "complete": True}
    assert sch["created_date"] == {"min": "2020-05-01", "max": "2023-02-10"}
    assert "Alpha Guide" in sch["meta"]["title"]["values"]


def test_created_date_filter_in_search(client):
    h, kb, _ = _setup(client)
    cases = [({"created_after": "2022-01-01"}, {"notes_bob.docx"}),
             ({"created_before": "2020-12-31"}, {"report_ada.docx"}),
             ({"created_after": "2020-05-01", "created_before": "2023-02-10"}, {"report_ada.docx", "notes_bob.docx"})]
    for filt, expected in cases:
        r = client.post(f"/api/knowledge-bases/{kb}/search", headers=h,
                        json={"query": "retrieval", "method": "sparse", "filters": filt})
        assert {x["filename"] for x in r.json()["hits"]} == expected, filt


def test_advanced_search_with_self_query_and_explicit_filter_precedence(client, use_llm):
    h, kb, _ = _setup(client)
    reply = {"query": "retrieval", "filters": {"meta": {"author": "Ada Lovelace"}}}
    use_llm(ScriptedLLM(reply))
    r = client.post(f"/api/knowledge-bases/{kb}/search/advanced", headers=h,
                    json={"query": "retrieval by Ada Lovelace", "method": "sparse", "self_query": True})
    body = r.json()
    assert [x["filename"] for x in body["hits"]] == ["report_ada.docx"]
    assert body["effective_query"] == "retrieval" and body["filters_applied"] == {"meta": {"author": "Ada Lovelace"}}
    use_llm(ScriptedLLM(reply))
    r = client.post(f"/api/knowledge-bases/{kb}/search/advanced", headers=h,
                    json={"query": "retrieval by Ada Lovelace", "method": "sparse", "self_query": True,
                          "filters": {"meta": {"author": "Bob"}}})
    assert [x["filename"] for x in r.json()["hits"]] == ["notes_bob.docx"]


def test_self_query_unparseable_output_falls_back(client, use_llm):
    h, kb, _ = _setup(client)
    use_llm(ScriptedLLM("I cannot do that"))
    body = _self_query(client, h, kb, "retrieval please").json()
    assert body["query"] == "retrieval please" and body["filters"] == {}
    assert body["warnings"] and body["step"]["fallback"] == "llm_output_unusable"


def test_self_query_isolation(client, use_llm):
    h, kb, _ = _setup(client)
    bob = register_and_login(client, "bob@example.com")
    llm = use_llm(ScriptedLLM({"query": "x", "filters": {}}))
    assert _self_query(client, bob, kb, "x").status_code == 404 and llm.calls == []