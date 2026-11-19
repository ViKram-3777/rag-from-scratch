from collections import Counter

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.document import DocumentChunk
from app.models.sparse import ChunkTerm
from app.retrieval.tokenizer import tokenize


def index_chunks(db: Session, rows) -> None:
    """Build BM25 term rows for embeddable (non-parent) chunks and set their token length.

    Rows must already be flushed (they need ids). token_len is at least 1, which also marks the
    chunk as indexed, so chunks with no searchable terms are not re-processed.
    """
    terms: list[dict] = []
    for r in rows:
        if r.level == "parent":
            continue
        toks = tokenize(r.content)
        r.token_len = max(1, len(toks))
        terms.extend({"chunk_id": r.id, "kb_id": r.kb_id, "term": t, "tf": n} for t, n in Counter(toks).items())
    stmt = pg_insert(ChunkTerm).on_conflict_do_nothing()
    for i in range(0, len(terms), 5000):
        db.execute(stmt, terms[i : i + 5000])


def ensure_sparse_index(db: Session, kb_id: int, batch: int = 2000) -> int:
    """Backfill chunks that have no term index yet (created before Phase 4). Returns chunks indexed."""
    total = 0
    while True:
        rows = db.scalars(
            select(DocumentChunk).where(DocumentChunk.kb_id == kb_id, DocumentChunk.level != "parent",
                                        DocumentChunk.token_len == 0).limit(batch)
        ).all()
        if not rows:
            return total
        index_chunks(db, rows)
        db.flush()
        total += len(rows)


# BM25 (Lucene-style IDF):  score(d, q) = SUM over query terms t present in d of
#   ln(1 + (N - df + 0.5) / (df + 0.5)) * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))
# N, df and avgdl are computed over all embeddable chunks of the knowledge base (filters only restrict
# which chunks may be returned, not the corpus statistics).
_BM25_SQL = """
WITH stats AS (
  SELECT COUNT(*)::float8 AS n, GREATEST(AVG(token_len), 1)::float8 AS avgdl
  FROM document_chunks WHERE kb_id = :kb AND level <> 'parent'
),
qt AS (
  SELECT t.term, COUNT(*)::float8 AS df
  FROM chunk_terms t
  WHERE t.kb_id = :kb AND t.term = ANY(CAST(:terms AS text[]))
  GROUP BY t.term
),
scored AS (
  SELECT t.chunk_id,
         SUM( ln(1 + (stats.n - qt.df + 0.5) / (qt.df + 0.5))
              * (t.tf * (:k1 + 1)) / (t.tf + :k1 * (1 - :b + :b * c.token_len / stats.avgdl)) ) AS score,
         ARRAY_AGG(t.term ORDER BY t.term) AS matched
  FROM chunk_terms t
  JOIN qt ON qt.term = t.term
  JOIN document_chunks c ON c.id = t.chunk_id
  CROSS JOIN stats
  WHERE t.kb_id = :kb {filter}
  GROUP BY t.chunk_id
  ORDER BY score DESC, t.chunk_id
  LIMIT :lim
)
SELECT c.id AS chunk_id, c.document_id, d.filename, d.file_type, c.chunk_index, c.level,
       c.content, c.start_char, c.end_char, s.score, s.matched
FROM scored s
JOIN document_chunks c ON c.id = s.chunk_id
JOIN documents d ON d.id = c.document_id
JOIN knowledge_bases kb ON kb.id = c.kb_id
WHERE c.kb_id = :kb AND kb.owner_id = :uid
ORDER BY s.score DESC, c.id
"""


def bm25_search(db: Session, *, kb_id: int, user_id: int, terms: list[str], limit: int,
                k1: float, b: float, filter_sql: str | None = None, filter_params: dict | None = None):
    flt = f"AND c.document_id IN ({filter_sql})" if filter_sql else ""
    params = {"kb": kb_id, "uid": user_id, "terms": terms, "lim": int(limit),
              "k1": float(k1), "b": float(b), **(filter_params or {})}
    return db.execute(text(_BM25_SQL.replace("{filter}", flt)), params).mappings().all()