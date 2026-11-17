import csv
import io
import json
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup


class IngestionError(Exception):
    pass


@dataclass
class Extracted:
    text: str
    metadata: dict[str, str] = field(default_factory=dict)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _pdf(raw: bytes) -> Extracted:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise IngestionError("Encrypted PDFs are not supported")
    pages = [(p.extract_text() or "") for p in reader.pages]
    meta = {"page_count": str(len(pages))}
    info = reader.metadata
    if info:
        if info.title:
            meta["title"] = str(info.title)
        if info.author:
            meta["author"] = str(info.author)
        try:
            if info.creation_date:
                meta["created_date"] = info.creation_date.date().isoformat()
        except Exception:   # malformed PDF date strings
            pass
    return Extracted("\n\n".join(pages), meta)


def _docx(raw: bytes) -> Extracted:
    from docx import Document

    d = Document(io.BytesIO(raw))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:  # tables are appended after paragraphs (original order is not preserved)
        for row in table.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    meta = {}
    if d.core_properties.title:
        meta["title"] = d.core_properties.title
    if d.core_properties.author:
        meta["author"] = d.core_properties.author
    if d.core_properties.created:
        meta["created_date"] = d.core_properties.created.date().isoformat()
    return Extracted("\n".join(parts), meta)


def _text(raw: bytes) -> Extracted:
    return Extracted(_decode(raw))


def _markdown(raw: bytes) -> Extracted:
    text = _decode(raw)
    m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    return Extracted(text, {"title": m.group(1).strip()} if m else {})


def _csv(raw: bytes) -> Extracted:
    text = _decode(raw)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if len(rows) < 2:
        raise IngestionError("CSV needs a header row and at least one data row")
    header = rows[0]
    lines = [
        "; ".join(f"{h}: {v}" for h, v in zip(header, row) if v.strip())
        for row in rows[1:]
    ]
    return Extracted("\n".join(lines), {"row_count": str(len(rows) - 1), "columns": ", ".join(header)[:500]})


def _flatten(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _flatten(v, f"{prefix}[{i}]")
    else:
        yield f"{prefix}: {obj}"


def _json(raw: bytes) -> Extracted:
    try:
        data = json.loads(_decode(raw))
    except json.JSONDecodeError as exc:
        raise IngestionError(f"Invalid JSON: {exc}")
    return Extracted("\n".join(_flatten(data)))


def _html(raw: bytes) -> Extracted:
    soup = BeautifulSoup(_decode(raw), "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    meta = {}
    if soup.title and soup.title.string:
        meta["title"] = soup.title.string.strip()
    return Extracted(soup.get_text("\n"), meta)


_EXTRACTORS = {"pdf": _pdf, "docx": _docx, "txt": _text, "md": _markdown,
               "csv": _csv, "json": _json, "html": _html}


def extract(file_type: str, raw: bytes) -> Extracted:
    try:
        return _EXTRACTORS[file_type](raw)
    except IngestionError:
        raise
    except Exception as exc:  # corrupt files raise assorted library errors
        raise IngestionError(f"Could not read {file_type.upper()} file: {exc}") from exc