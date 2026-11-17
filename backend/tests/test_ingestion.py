import io
import json

import pytest
from docx import Document as DocxDocument

from app.ingestion.cleaning import clean_text
from app.ingestion.extractors import IngestionError, extract
from app.ingestion.metadata import classify
from app.ingestion.validation import validate_upload


def test_clean_text():
    raw = "Hello\u00a0 world\r\n\r\n\r\n\r\nretriev-\nal \x00works\tfine"
    assert clean_text(raw, dehyphenate=True) == "Hello world\n\nretrieval works fine"


def test_csv_rows_become_searchable_text():
    e = extract("csv", b"name,city\nAda,London\nLinus,Helsinki\n")
    assert "name: Ada; city: London" in e.text and e.metadata["row_count"] == "2"


def test_json_flattened():
    e = extract("json", json.dumps({"a": {"b": [1, 2]}}).encode())
    assert "a.b[0]: 1" in e.text and "a.b[1]: 2" in e.text


def test_invalid_json_raises():
    with pytest.raises(IngestionError):
        extract("json", b"{not json")


def test_html_strips_scripts_and_reads_title():
    e = extract("html", b"<html><head><title>T</title><script>evil()</script></head><body><p>Body text</p></body></html>")
    assert "Body text" in e.text and "evil" not in e.text and e.metadata["title"] == "T"


def test_markdown_title():
    assert extract("md", b"# My Doc\n\ntext").metadata["title"] == "My Doc"


def test_docx_roundtrip():
    d = DocxDocument()
    d.add_paragraph("Hello from docx")
    buf = io.BytesIO()
    d.save(buf)
    assert "Hello from docx" in extract("docx", buf.getvalue()).text
    validate_upload("docx", buf.getvalue())


def test_validation_rejects_mismatched_content():
    for ext, data in [("pdf", b"just text"), ("docx", b"not a zip"), ("txt", b"bin\x00ary"), ("txt", b"")]:
        with pytest.raises(ValueError):
            validate_upload(ext, data)


def test_classify():
    assert classify("csv", "") == "tabular_data"
    assert classify("txt", "The agreement hereby states liability and the clause applies") == "legal"
    assert classify("txt", "nothing special here") == "general"