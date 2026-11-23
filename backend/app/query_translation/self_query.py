import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm.base import LLMProvider
from app.models.document import Document, DocumentMetadata
from app.query_translation.parsing import clean_text, parse_json_object
from app.query_translation.techniques import SYSTEM_BASE, Step, meta, wrap
from app.schemas.retrieval import MetadataFilter

_SKIP_KEYS = {"char_count", "word_count", "size_bytes", "row_count", "page_count", "columns", "file_type"}
MAX_VALUES = 15

_INSTRUCTIONS = (
    "Split the user's request into (1) the search text and (2) metadata filters, using ONLY the schema below. "
    "Use a filter value only if it appears in the schema lists; never invent values. If the request implies no "
    "filter, return empty filters. The search text keeps the topic words and drops the filter words. "
    "Today is {today}. created_after / created_before are the document's own creation date (YYYY-MM-DD, "
    "created_before is inclusive); uploaded_after / uploaded_before are when it was uploaded. "
    'Output: {"query": "...", "filters": {"file_types": [], "doc_classes": [], "meta": {"author": "..."}, '
    '"created_after": "YYYY-MM-DD", "created_before": "YYYY-MM-DD", "uploaded_after": "...", "uploaded_before": "..."}}'
)


def _safe(value: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()


def load_schema(db: Session, kb_id: int) -> dict:
    """What can actually be filtered on in this knowledge base (ready documents only)."""
    ready = (Document.kb_id == kb_id, Document.status == "ready")
    file_types = sorted(db.scalars(select(Document.file_type).where(*ready).distinct()).all())
    doc_classes = sorted(c for c in db.scalars(select(Document.doc_class).where(*ready).distinct()).all() if c)
    rows = db.execute(
        select(DocumentMetadata.key, DocumentMetadata.value)
        .where(DocumentMetadata.document_id.in_(select(Document.id).where(*ready)),
               DocumentMetadata.key.notin_(_SKIP_KEYS))
    ).all()
    grouped: dict[str, set[str]] = {}
    for key, value in rows:
        grouped.setdefault(key, set()).add(_safe(value))
    created = grouped.pop("created_date", set())
    meta_schema = {}
    for key, vals in sorted(grouped.items()):
        usable = sorted(v for v in vals if v and len(v) <= 60)
        meta_schema[key] = {"values": usable[:MAX_VALUES],
                            "complete": len(usable) == len(vals) and len(usable) <= MAX_VALUES}
    lo, hi = db.execute(select(func.min(Document.created_at), func.max(Document.created_at)).where(*ready)).one()
    return {"file_types": file_types, "doc_classes": doc_classes, "meta": meta_schema,
            "created_date": {"min": min(created), "max": max(created)} if created else None,
            "uploaded": {"min": lo.date().isoformat(), "max": hi.date().isoformat()} if lo else None}


def _parse_dt(value) -> datetime:
    dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_self_query(raw, schema: dict, original: str) -> tuple[str, MetadataFilter | None, list[str]]:
    """Turn untrusted LLM output into a filter that can only reference things that exist in the KB."""
    warnings: list[str] = []
    data = raw if isinstance(raw, dict) else {}
    query = clean_text(data.get("query"), 500) or original
    f = data.get("filters") or {}
    if not isinstance(f, dict):
        warnings.append("filters ignored: not an object")
        f = {}
    out: dict = {}

    for field_name, allowed in (("file_types", schema["file_types"]), ("doc_classes", schema["doc_classes"])):
        vals = f.get(field_name)
        if not vals:
            continue
        vals = [vals] if isinstance(vals, str) else vals
        if not isinstance(vals, list):
            warnings.append(f"{field_name} ignored: not a list")
            continue
        canon = {a.lower(): a for a in allowed}
        keep = []
        for v in vals:
            key = str(v).strip().lower()
            key = key.lstrip(".") if field_name == "file_types" else key
            if key in canon:
                keep.append(canon[key])
            else:
                warnings.append(f"dropped {field_name} value '{v}': not present in this knowledge base")
        if keep:
            out[field_name] = keep

    meta_in = f.get("meta")
    if isinstance(meta_in, dict):
        keys = {k.lower(): k for k in schema["meta"]}
        kept = {}
        for k, v in list(meta_in.items())[:10]:
            canon_key = keys.get(str(k).strip().lower())
            if canon_key is None:
                warnings.append(f"dropped metadata key '{k}': not present in this knowledge base")
                continue
            value, info = clean_text(v, 512), schema["meta"][canon_key]
            if info["complete"]:   # the full value list is known, so unknown values are hallucinations
                known = {x.lower(): x for x in info["values"]}
                if value.lower() not in known:
                    warnings.append(f"dropped {canon_key} '{v}': no document has that value")
                    continue
                value = known[value.lower()]
            if value:
                kept[canon_key] = value
        if kept:
            out["meta"] = kept
    elif meta_in:
        warnings.append("meta ignored: not an object")

    dates: dict = {}
    for name in ("created_after", "created_before"):
        if f.get(name) not in (None, ""):
            try:
                dates[name] = date.fromisoformat(str(f[name])[:10])
            except ValueError:
                warnings.append(f"dropped {name} '{f[name]}': not a valid date")
    for name in ("uploaded_after", "uploaded_before"):
        if f.get(name) not in (None, ""):
            try:
                dates[name] = _parse_dt(f[name])
            except ValueError:
                warnings.append(f"dropped {name} '{f[name]}': not a valid date")
    for lo, hi in (("created_after", "created_before"), ("uploaded_after", "uploaded_before")):
        if lo in dates and hi in dates and dates[lo] > dates[hi]:
            warnings.append(f"dropped {lo}/{hi}: start is after end")
            del dates[lo], dates[hi]
    out.update(dates)

    try:
        return query, (MetadataFilter(**out) if out else None), warnings
    except ValidationError:
        return query, None, warnings + ["filters dropped: failed validation"]


@dataclass
class SelfQueryResult:
    query: str
    filter: MetadataFilter | None
    warnings: list[str] = field(default_factory=list)
    step: Step | None = None


def self_query(llm: LLMProvider, query: str, schema: dict) -> SelfQueryResult:
    # Metadata values come from uploaded files, so they are sanitised, JSON-encoded and length-limited
    # above, and the model's answer is validated against the same schema: the worst case is a wrong filter.
    system = ("TASK: self_query\n" + SYSTEM_BASE + "\n"
              + _INSTRUCTIONS.replace("{today}", date.today().isoformat()) + "\nSCHEMA: " + json.dumps(schema))
    res = llm.complete(system, wrap(query), temperature=0.0, max_tokens=300, json_mode=True)
    data = parse_json_object(res.text)
    if data is None:
        step = Step("self_query", query, {"query": query, "filters": {}}, res.latency_ms, meta(res), "llm_output_unusable")
        return SelfQueryResult(query, None, ["self-query output could not be parsed; no filters applied"], step)
    q, flt, warnings = validate_self_query(data, schema, query)
    step = Step("self_query", query, {"query": q, "filters": flt.model_dump(mode="json", exclude_none=True) if flt else {}},
                res.latency_ms, meta(res))
    return SelfQueryResult(q, flt, warnings, step)