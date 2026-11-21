from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.orm import Session

_OPS = {"cosine": "<=>", "ip": "<#>", "l2": "<->"}   # must match the operator class of the HNSW index


def to_pgvector(vec) -> str:
    return "[" + ",".join(f"{float(x):.7g}" for x in vec) + "]"


def similarity(metric: str, distance: float) -> float:
    """Higher is better. cosine: 1 - distance; ip (pgvector returns -inner product) and l2: -distance."""
    return 1.0 - distance if metric == "cosine" else -distance


def build_dense_sql(model, filter_sql: str | None) -> str:
    # model.id / model.dim are ints from our own table, so interpolating them is safe. They must be
    # literals (not parameters) so the planner can match the per-model partial HNSW expression index.
    n, mid, op = int(model.dim), int(model.id), _OPS[model.metric]
    extra = ""
    if filter_sql:
        extra = (f"AND e.chunk_id IN (SELECT c2.id FROM document_chunks c2 "
                 f"WHERE c2.document_id IN ({filter_sql}))")
    return f"""
    WITH nn AS (
      SELECT e.chunk_id, (e.embedding::vector({n}) {op} CAST(:q AS vector({n}))) AS distance
      FROM chunk_embeddings e
      WHERE e.model_id = {mid} AND e.kb_id = :kb {extra}
      ORDER BY e.embedding::vector({n}) {op} CAST(:q AS vector({n}))
      LIMIT :lim
    )
    SELECT c.id AS chunk_id, c.document_id, d.filename, d.file_type, c.chunk_index, c.level,
           c.content, c.start_char, c.end_char, nn.distance
    FROM nn
    JOIN document_chunks c ON c.id = nn.chunk_id
    JOIN documents d ON d.id = c.document_id
    JOIN knowledge_bases kb ON kb.id = c.kb_id
    WHERE c.kb_id = :kb AND kb.owner_id = :uid
    ORDER BY nn.distance, c.id
    """


@contextmanager
def _planner(db: Session, mode: str, ef_search: int):
    applied: list[str] = []
    notes: dict = {"search_mode": mode}
    try:
        if mode == "exact":          # never use the HNSW index: exact scan of this KB's vectors
            db.execute(text("SET LOCAL enable_indexscan = off"))
            applied.append("enable_indexscan")
        elif mode == "ann":          # force the HNSW index
            for name in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
                db.execute(text(f"SET LOCAL {name} = off"))
                applied.append(name)
            ef = min(max(int(ef_search), 40), 1000)
            db.execute(text(f"SET LOCAL hnsw.ef_search = {ef}"))
            applied.append("hnsw.ef_search")
            notes["ef_search"] = ef
            try:                      # pgvector >= 0.8 only; keeps filtered ANN from under-returning
                with db.begin_nested():
                    db.execute(text("SET LOCAL hnsw.iterative_scan = 'relaxed_order'"))
                applied.append("hnsw.iterative_scan")
                notes["iterative_scan"] = True
            except Exception:
                notes["iterative_scan"] = False
        yield notes
    finally:
        try:
            for name in applied:
                db.execute(text(f"RESET {name}"))
        except Exception:
            pass


def run_dense(db: Session, *, model, kb_id: int, user_id: int, qvec, limit: int,
              filter_sql: str | None, filter_params: dict, mode: str, explain: bool = False):
    sql = build_dense_sql(model, filter_sql)
    params = {"q": to_pgvector(qvec), "kb": kb_id, "uid": user_id, "lim": int(limit), **filter_params}
    plan = None
    with _planner(db, mode, limit) as notes:
        if explain:
            plan = [r[0] for r in db.execute(text("EXPLAIN " + sql), params).all()]
        rows = db.execute(text(sql), params).mappings().all()
    return rows, notes, plan