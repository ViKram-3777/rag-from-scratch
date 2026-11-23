import re

LABELS = ("semantic", "keyword", "hybrid", "sql", "graph")

_SQL = re.compile(r"\b(how many|number of|count of|average|avg|sum of|total (?:number|count|amount|revenue|sales)"
                  r"|maximum|minimum|highest|lowest|group by|top \d+|per (?:month|year|week|day|category))\b", re.I)
_GRAPH = re.compile(r"\b(relationships? between|related to|connected to|connection between|who (?:works|worked) "
                    r"(?:with|for)|reports? to|depends on|linked to|path between|neighbou?rs? of|collaborat\w+ with)\b", re.I)
_KEYWORD = re.compile(r'"[^"]+"|\b[A-Za-z]{2,}-\d+\b|\b0x[0-9a-fA-F]+\b|\bv?\d+\.\d+(?:\.\d+)+\b|\b[A-Z]\d{3,}\b'
                      r"|[\w./-]+\.(?:py|js|ts|json|ya?ml|sql|md)\b")
_SEMANTIC = re.compile(r"^(?:how|why|what|explain|describe|compare|when should|can you explain)\b"
                       r"|\b(?:explain|difference between|pros and cons|best way to|overview of)\b", re.I)


def classify_heuristic(query: str) -> tuple[str, str]:
    """Local rule-based router (no LLM). Fast and predictable, but it only sees surface patterns."""
    q = query.strip()
    if _SQL.search(q):
        return "sql", "aggregation or counting wording"
    if _GRAPH.search(q):
        return "graph", "relationship wording between entities"
    kw, sem = bool(_KEYWORD.search(q)), bool(_SEMANTIC.search(q))
    if kw and sem:
        return "hybrid", "has both exact identifiers and a natural-language question"
    if kw:
        return "keyword", "contains quoted text, an identifier or a code"
    return "semantic", "natural-language question without exact identifiers" if sem else "no exact-match signals"