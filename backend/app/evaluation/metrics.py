"""Retrieval metrics, implemented locally. Relevance is judged at document level: a question lists the
documents that answer it, and the ranked list is the order in which documents first appear in the hits.
Document IDs survive re-chunking; chunk IDs do not, so labels stay valid when a document is re-indexed."""
import math
from statistics import fmean

RETRIEVAL_METRICS = ("hit_rate", "mrr", "ndcg", "recall", "precision")


def ranked_documents(hits: list[dict]) -> list[int]:
    """Distinct document IDs in the order they first appear in the ranked chunk hits."""
    seen: dict[int, None] = {}
    for h in hits:
        doc = h.get("document_id")
        if doc is not None and doc not in seen:
            seen[doc] = None
    return list(seen)


def hit_rate(ranked: list[int], relevant: set[int]) -> float:
    """1 if any relevant document was retrieved, else 0."""
    return 1.0 if any(d in relevant for d in ranked) else 0.0


def reciprocal_rank(ranked: list[int], relevant: set[int]) -> float:
    """1 / rank of the first relevant document (0 if none). Averaged over questions this is MRR."""
    for i, d in enumerate(ranked, start=1):
        if d in relevant:
            return 1.0 / i
    return 0.0


def ndcg(ranked: list[int], relevant: set[int]) -> float:
    """Binary-relevance nDCG over the retrieved list: DCG / the best DCG possible for this many results."""
    if not relevant or not ranked:
        return 0.0
    dcg = sum(1.0 / math.log2(i + 1) for i, d in enumerate(ranked, start=1) if d in relevant)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), len(ranked)) + 1))
    return dcg / ideal if ideal else 0.0


def recall(ranked: list[int], relevant: set[int]) -> float:
    """Share of the relevant documents that were retrieved."""
    return len(relevant & set(ranked)) / len(relevant) if relevant else 0.0


def precision(ranked: list[int], relevant: set[int]) -> float:
    """Share of the retrieved documents that are relevant."""
    return len(relevant & set(ranked)) / len(ranked) if ranked else 0.0


def retrieval_metrics(hits: list[dict], relevant_ids: list[int]) -> dict | None:
    """All retrieval metrics for one question, or None when the question has no labelled documents."""
    relevant = set(relevant_ids)
    if not relevant:
        return None
    ranked = ranked_documents(hits)
    return {"hit_rate": hit_rate(ranked, relevant), "mrr": reciprocal_rank(ranked, relevant),
            "ndcg": round(ndcg(ranked, relevant), 6), "recall": round(recall(ranked, relevant), 6),
            "precision": round(precision(ranked, relevant), 6)}


def mean_or_none(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(fmean(present), 6) if present else None
