import json
import re


def parse_json_object(text: str) -> dict | None:
    """Parse an LLM reply into a dict: plain JSON, fenced JSON, or JSON embedded in prose."""
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.IGNORECASE)
    i, j = s.find("{"), s.rfind("}")
    for candidate in (s, s[i : j + 1] if 0 <= i < j else ""):
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def clean_text(value, max_len: int = 300) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:max_len]


def clean_queries(items, original: str, limit: int) -> list[str]:
    """Strings only, whitespace-collapsed, truncated, de-duplicated, never equal to the original."""
    if not isinstance(items, list):
        return []
    seen = {original.strip().lower()}
    out: list[str] = []
    for item in items:
        s = clean_text(item, 300)
        if not s or s.lower() in seen:
            continue
        seen.add(s.lower())
        out.append(s)
        if len(out) >= limit:
            break
    return out