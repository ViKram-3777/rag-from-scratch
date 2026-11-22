import time

from app.reranking.base import Reranker


def spearman(before: list[int], after: list[int]) -> float | None:
    """Spearman rank correlation between two rankings of the same items (1 = same order, -1 = reversed)."""
    n = len(before)
    if n < 2:
        return None
    d2 = sum((b - a) ** 2 for b, a in zip(before, after))
    return round(1 - 6 * d2 / (n * (n * n - 1)), 4)


def rerank_hits(reranker: Reranker, query: str, hits: list[dict], top_n: int) -> tuple[list[dict], dict]:
    """Rescore the first `top_n` hits with the reranker. Returns new hit dicts (inputs are not mutated)."""
    cand = hits[:top_n]
    t = time.perf_counter()
    scores = reranker.score(query, [h["content"] for h in cand])
    ms = round((time.perf_counter() - t) * 1000, 2)
    if len(scores) != len(cand):
        raise ValueError(f"reranker returned {len(scores)} scores for {len(cand)} passages")
    order = sorted(range(len(cand)), key=lambda i: (-scores[i], i))   # ties keep the retrieval order
    out = []
    for new_rank, i in enumerate(order, start=1):
        before = i + 1
        out.append({**cand[i], "scores": {**cand[i]["scores"], "rerank": round(scores[i], 6)},
                    "rank": new_rank, "rank_before": before, "rank_after": new_rank,
                    "rank_change": before - new_rank})   # positive = moved up
    summary = {"model": reranker.name, "candidates": len(cand), "ms": ms,
               "top1_changed": bool(cand) and order[0] != 0,
               "moved_up": sum(1 for h in out if h["rank_change"] > 0),
               "moved_down": sum(1 for h in out if h["rank_change"] < 0),
               "spearman": spearman([h["rank_before"] for h in out], [h["rank_after"] for h in out])}
    return out, summary