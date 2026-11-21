from collections import defaultdict
from dataclasses import dataclass


@dataclass
class FusedItem:
    chunk_id: int
    score: float
    ranks: dict[str, int]   # retriever name -> 1-based rank


def reciprocal_rank_fusion(rankings: dict[str, list[int]], k: int = 60,
                           weights: dict[str, float] | None = None) -> list[FusedItem]:
    """Reciprocal Rank Fusion: score(d) = SUM over retrievers of weight / (k + rank).

    Uses ranks only, so scores from different retrievers (cosine vs BM25) never need normalising.
    Ties break on best rank, then chunk id, so the output is deterministic.
    """
    scores: dict[int, float] = defaultdict(float)
    ranks: dict[int, dict[str, int]] = defaultdict(dict)
    for name, ids in rankings.items():
        w = (weights or {}).get(name, 1.0)
        for rank, cid in enumerate(ids, start=1):
            if name in ranks[cid]:   # ignore duplicates within one list
                continue
            ranks[cid][name] = rank
            scores[cid] += w / (k + rank)
    items = [FusedItem(cid, scores[cid], ranks[cid]) for cid in scores]
    items.sort(key=lambda it: (-it.score, min(it.ranks.values()), it.chunk_id))
    return items