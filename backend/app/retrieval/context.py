from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.retrieval.tokenizer import tokenize

_COLS = "c.id, c.document_id, c.chunk_index, c.level, c.parent_chunk_id, c.content, c.start_char, c.end_char"
# Both queries join the owner check, so another user's chunks can never come back (defence in depth).
_BY_IDS = text(f"SELECT {_COLS} FROM document_chunks c JOIN knowledge_bases kb ON kb.id = c.kb_id "
               "WHERE c.kb_id = :kb AND kb.owner_id = :uid AND c.id = ANY(CAST(:ids AS int[]))")
_NEIGHBOURS = text(
    f"SELECT DISTINCT {_COLS} FROM unnest(CAST(:docs AS int[]), CAST(:los AS int[]), CAST(:his AS int[]), "
    "CAST(:lvls AS text[])) AS w(doc, lo, hi, lvl) "
    "JOIN document_chunks c ON c.document_id = w.doc AND c.chunk_index BETWEEN w.lo AND w.hi AND c.level = w.lvl "
    "JOIN knowledge_bases kb ON kb.id = c.kb_id WHERE c.kb_id = :kb AND kb.owner_id = :uid")


def _fetch(db: Session, stmt, **params) -> list[dict]:
    return [dict(r) for r in db.execute(stmt, params).mappings().all()]


def stitch(rows: list[dict]) -> tuple[str, int, int]:
    """Join chunks of ONE document into text using their character offsets, so overlaps are not repeated."""
    rows = sorted(rows, key=lambda r: (r["start_char"], -r["end_char"]))
    out, end = rows[0]["content"], rows[0]["end_char"]
    for r in rows[1:]:
        if r["end_char"] <= end:
            continue
        out += r["content"][end - r["start_char"]:] if r["start_char"] <= end else "\n" + r["content"]
        end = r["end_char"]
    return out, rows[0]["start_char"], end


def covered_fraction(spans: list[tuple[int, int]], start: int, end: int) -> float:
    if end <= start:
        return 1.0
    merged: list[list[int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return sum(max(0, min(e, end) - max(s, start)) for s, e in merged) / (end - start)


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def build_context(db: Session, *, kb_id: int, user_id: int, hits: list[dict], expand_parents: bool = True,
                  window: int = 0, dedupe: bool = True, coverage_threshold: float = 0.8,
                  near_duplicate_jaccard: float = 0.9) -> dict:
    """Turn ranked hits into de-duplicated context blocks (parent expansion, neighbour window, merging)."""
    ids = [h["chunk_id"] for h in hits]
    rows = {r["id"]: r for r in _fetch(db, _BY_IDS, kb=kb_id, uid=user_id, ids=ids)} if ids else {}
    parents: dict[int, dict] = {}
    if expand_parents:
        pids = sorted({r["parent_chunk_id"] for r in rows.values() if r["level"] == "child" and r["parent_chunk_id"]})
        if pids:
            parents = {r["id"]: r for r in _fetch(db, _BY_IDS, kb=kb_id, uid=user_id, ids=pids)}

    neighbours: dict[tuple, list[dict]] = defaultdict(list)
    if window > 0:
        wanted = {(r["document_id"], r["chunk_index"] - window, r["chunk_index"] + window, r["level"])
                  for r in rows.values() if r["level"] != "parent" and r["parent_chunk_id"] not in parents}
        if wanted:
            docs, los, his, lvls = zip(*sorted(wanted))
            for r in _fetch(db, _NEIGHBOURS, kb=kb_id, uid=user_id,
                            docs=list(docs), los=list(los), his=list(his), lvls=list(lvls)):
                neighbours[(r["document_id"], r["level"])].append(r)

    units = []
    for i, h in enumerate(hits, start=1):
        r = rows.get(h["chunk_id"])
        if r is None:   # not visible to this user in this knowledge base
            continue
        kind = None
        if r["level"] == "child" and r["parent_chunk_id"] in parents:
            unit_rows, kind = [parents[r["parent_chunk_id"]]], "parent"
        elif window > 0 and r["level"] != "parent":
            lo, hi = r["chunk_index"] - window, r["chunk_index"] + window
            unit_rows = [n for n in neighbours[(r["document_id"], r["level"])] if lo <= n["chunk_index"] <= hi] or [r]
            kind = "neighbours" if len(unit_rows) > 1 else None
        else:
            unit_rows = [r]
        units.append({"rank": h.get("rank", i), "hit": h["chunk_id"], "doc": r["document_id"],
                      "filename": h.get("filename"), "rows": unit_rows, "kind": kind,
                      "start": min(x["start_char"] for x in unit_rows), "end": max(x["end_char"] for x in unit_rows)})

    accepted, dropped = [], []
    spans: dict[int, list[tuple[int, int]]] = defaultdict(list)
    token_sets: list[set] = []
    for u in units:
        toks: set = set()
        if dedupe:
            frac = covered_fraction(spans[u["doc"]], u["start"], u["end"])
            if frac >= coverage_threshold:
                dropped.append({"chunk_id": u["hit"], "rank": u["rank"], "reason": "covered_by_higher_ranked",
                                "coverage": round(frac, 3)})
                continue
            toks = set(tokenize(stitch(u["rows"])[0]))
            if any(jaccard(toks, other) >= near_duplicate_jaccard for other in token_sets):
                dropped.append({"chunk_id": u["hit"], "rank": u["rank"], "reason": "near_duplicate"})
                continue
        spans[u["doc"]].append((u["start"], u["end"]))
        token_sets.append(toks)
        accepted.append(u)

    merged: list[dict] = []
    by_doc: dict[int, list[dict]] = defaultdict(list)
    for u in accepted:
        by_doc[u["doc"]].append(u)
    for doc, us in by_doc.items():
        cur = None
        for u in sorted(us, key=lambda x: x["start"]):
            if cur is not None and u["start"] <= cur["end"]:
                cur["rows"].update({r["id"]: r for r in u["rows"]})
                cur["end"] = max(cur["end"], u["end"])
                cur["ranks"].append(u["rank"])
                cur["hits"].append(u["hit"])
                cur["kinds"] |= {u["kind"]} - {None}
            else:
                cur = {"doc": doc, "filename": u["filename"], "end": u["end"],
                       "rows": {r["id"]: r for r in u["rows"]}, "ranks": [u["rank"]],
                       "hits": [u["hit"]], "kinds": {u["kind"]} - {None}}
                merged.append(cur)

    blocks = []
    for i, m in enumerate(sorted(merged, key=lambda m: min(m["ranks"])), start=1):
        content, start, end = stitch(list(m["rows"].values()))
        blocks.append({"block": i, "document_id": m["doc"], "filename": m["filename"], "start_char": start,
                       "end_char": end, "content": content, "chars": len(content),
                       "chunk_ids": [r["id"] for r in sorted(m["rows"].values(), key=lambda r: r["start_char"])],
                       "matched_chunk_ids": m["hits"], "hit_ranks": sorted(m["ranks"]),
                       "expanded": sorted(m["kinds"])})
    return {"blocks": blocks, "dropped": dropped}