import re

from app.retrieval.tokenizer import tokenize

_GROUP = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")
_MARK = re.compile(r"\[(\d{1,3})\]")
_PUNCT_THEN_MARK = re.compile(r"([.!?])\s*((?:\[\d{1,3}\])+)")
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")
_META = re.compile(r"\b(?:does not|do not|doesn't|don't|not (?:mention|contain|include|specify|provide|say)|"
                   r"no (?:information|mention|details?)|insufficient|cannot|can't|unable|missing)\b", re.I)
WEAK_SUPPORT = 0.5


def validate_markers(text: str, n_blocks: int) -> tuple[str, list[int], list[int]]:
    """Remove citation markers that do not point at a real passage. Returns (clean text, valid, invalid).
    Markers like [1, 2] are normalised to [1][2]."""
    valid: set[int] = set()
    invalid: set[int] = set()

    def repl(m: re.Match) -> str:
        nums = [int(x) for x in re.split(r"\s*,\s*", m.group(1))]
        keep = [x for x in nums if 1 <= x <= n_blocks]
        valid.update(keep)
        invalid.update(x for x in nums if x not in keep)
        return "".join(f"[{x}]" for x in dict.fromkeys(keep))

    cleaned = _GROUP.sub(repl, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)
    return cleaned.strip(), sorted(valid), sorted(invalid)


def analyze(answer: str, blocks: list[dict]) -> dict:
    """Deterministic per-sentence checks (NOT proof of correctness): is the sentence cited, how many of its
    words appear in the passages it cites, and do numbers it states appear there."""
    block_terms = [set(tokenize(b["content"])) for b in blocks]
    all_terms = set().union(*block_terms)
    sentences = []
    for s in _SENT.split(_PUNCT_THEN_MARK.sub(r"\2\1", answer)):
        s = s.strip()
        if not s:
            continue
        bare = _GROUP.sub("", s).strip()
        terms = set(tokenize(bare))
        if len(terms) < 3:   # fragments and headings
            continue
        cites = sorted({int(x) for x in _MARK.findall(s) if 1 <= int(x) <= len(blocks)})
        meta = bool(_META.search(bare))
        pool = set().union(*(block_terms[c - 1] for c in cites)) if cites else all_terms
        support = len(terms & pool) / len(terms)
        numbers = sorted(t for t in terms if t.isdigit() and t not in pool)
        sentences.append({"text": s, "citations": cites, "meta": meta, "uncited": not cites and not meta,
                          "lexical_support": round(support, 3), "missing_numbers": numbers,
                          "weak": (not meta) and (support < WEAK_SUPPORT or bool(numbers))})
    return {"sentences": sentences,
            "factual_count": sum(1 for x in sentences if not x["meta"]),
            "uncited_count": sum(1 for x in sentences if x["uncited"]),
            "weak_count": sum(1 for x in sentences if x["weak"])}


def heuristic_support(analysis: dict) -> tuple[str, list[str]]:
    """Fallback verdict from the lexical checks when no LLM judge is available."""
    facts = [s for s in analysis["sentences"] if not s["meta"]]
    if not facts:
        return "supported", []
    bad = [s for s in facts if s["uncited"] or s["weak"]]
    level = "supported" if not bad else ("not_supported" if len(bad) / len(facts) > 0.5 else "partially_supported")
    return level, [re.sub(r"\s+", " ", _GROUP.sub("", s["text"])).strip()[:200] for s in bad][:5]