from app.generation.tokens import estimate_tokens

BLOCK_OVERHEAD = 16   # tokens for the "[n] source: filename" header of each passage
MIN_PARTIAL = 60      # do not bother truncating a block into less than this many tokens


def _cut(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    cut = text[: max(1, max_chars)]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "), cut.rfind("\n"))
    if end >= len(cut) * 0.5:
        return cut[: end + 1].rstrip()
    sp = cut.rfind(" ")
    return (cut[:sp] if sp > 0 else cut).rstrip()


def fit_blocks(blocks: list[dict], budget_tokens: int, max_blocks: int) -> tuple[list[dict], dict]:
    """Keep blocks in rank order while they fit; truncate at most the first block that does not fit
    entirely (cut at a sentence boundary); drop the rest. Returns (selected, report)."""
    selected: list[dict] = []
    report: list[dict] = []
    used = 0
    for b in blocks:
        cost = estimate_tokens(b["content"]) + BLOCK_OVERHEAD
        entry = {"filename": b["filename"], "document_id": b["document_id"], "estimated_tokens": cost}
        if len(selected) >= max_blocks:
            report.append({**entry, "action": "dropped", "reason": "max_context_blocks"})
            continue
        if used + cost <= budget_tokens:
            selected.append({**b, "truncated": False})
            used += cost
            report.append({**entry, "action": "included"})
            continue
        room = budget_tokens - used - BLOCK_OVERHEAD
        text = _cut(b["content"], int(room * 4)) if room >= MIN_PARTIAL else ""
        while text and estimate_tokens(text) > room and len(text) > 40:
            text = _cut(text, int(len(text) * 0.85))
        if text and estimate_tokens(text) <= room:
            part = estimate_tokens(text) + BLOCK_OVERHEAD
            selected.append({**b, "content": text, "truncated": True})
            used += part
            report.append({**entry, "action": "truncated", "estimated_tokens": part, "original_tokens": cost})
        else:
            report.append({**entry, "action": "dropped", "reason": "token_budget"})
    return selected, {"budget_tokens": budget_tokens, "used_tokens": used, "blocks": report}