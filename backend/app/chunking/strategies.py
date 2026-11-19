from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from app.chunking.config import ChunkConfig
from app.embeddings.base import Embedder

Span = tuple[int, int]
_SEPARATORS = ("\n\n", "\n", ". ", " ", "")
_SENT_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    text: str
    start: int
    end: int
    level: str = "flat"            # flat | parent | child
    parent_index: int | None = None  # index into the returned list (children only)


# ---------- span helpers (all chunkers work on [start, end) offsets) ----------

def _split_spans(text: str, start: int, end: int, size: int, seps=_SEPARATORS) -> list[Span]:
    """Recursively split [start, end) into contiguous spans of at most `size` chars."""
    if end - start <= size:
        return [(start, end)]
    if not seps or seps[0] == "":
        return [(s, min(s + size, end)) for s in range(start, end, size)]
    sep, spans, cur = seps[0], [], start
    idx = text.find(sep, cur, end)
    while idx != -1:
        nxt = idx + len(sep)
        spans.append((cur, nxt))
        cur = nxt
        idx = text.find(sep, cur, end)
    if cur < end:
        spans.append((cur, end))
    if len(spans) == 1:
        return _split_spans(text, start, end, size, seps[1:])
    out: list[Span] = []
    for s, e in spans:
        out.extend(_split_spans(text, s, e, size, seps[1:]) if e - s > size else [(s, e)])
    return out


def _pack(spans: list[Span], size: int, overlap: int) -> list[Span]:
    """Greedily merge contiguous spans into chunks <= size, carrying `overlap` chars forward."""
    chunks: list[Span] = []
    cur: list[Span] = []
    cur_len = 0
    for sp in spans:
        ln = sp[1] - sp[0]
        if cur and cur_len + ln > size:
            chunks.append((cur[0][0], cur[-1][1]))
            keep: list[Span] = []
            kept = 0
            for prev in reversed(cur):
                pl = prev[1] - prev[0]
                if kept + pl > overlap:
                    break
                keep.insert(0, prev)
                kept += pl
            cur, cur_len = keep, kept
            if cur_len + ln > size:
                cur, cur_len = [], 0
        cur.append(sp)
        cur_len += ln
    if cur:
        chunks.append((cur[0][0], cur[-1][1]))
    return chunks


def _to_chunks(text: str, spans: list[Span], level="flat", parent_index=None) -> list[Chunk]:
    out = []
    for s, e in spans:
        seg = text[s:e]
        lead = len(seg) - len(seg.lstrip())
        stop = len(seg.rstrip())
        if stop - lead <= 0:
            continue
        out.append(Chunk(text[s + lead : s + stop], s + lead, s + stop, level, parent_index))
    return out


def _sentence_spans(text: str, start: int = 0, end: int | None = None) -> list[Span]:
    end = len(text) if end is None else end
    spans, cur = [], start
    for m in _SENT_END.finditer(text, start, end):
        if m.end() > cur:
            spans.append((cur, m.end()))
            cur = m.end()
    if cur < end:
        spans.append((cur, end))
    return spans


def _expand_long(text: str, spans: list[Span], size: int) -> list[Span]:
    out: list[Span] = []
    for s, e in spans:
        out.extend(_split_spans(text, s, e, size, (" ", "")) if e - s > size else [(s, e)])
    return out


# ---------- strategies ----------

def fixed_chunks(text: str, size: int, overlap: int) -> list[Chunk]:
    step = size - overlap
    spans = []
    for s in range(0, len(text), step):
        e = min(s + size, len(text))
        spans.append((s, e))
        if e == len(text):
            break
    return _to_chunks(text, spans)


def recursive_chunks(text: str, size: int, overlap: int, start: int = 0, end: int | None = None,
                     level: str = "flat", parent_index: int | None = None) -> list[Chunk]:
    end = len(text) if end is None else end
    spans = _pack(_split_spans(text, start, end, size), size, overlap)
    return _to_chunks(text, spans, level, parent_index)


def sentence_chunks(text: str, size: int, overlap: int) -> list[Chunk]:
    spans = _expand_long(text, _sentence_spans(text), size)
    return _to_chunks(text, _pack(spans, size, overlap))


def semantic_chunks(text: str, size: int, embedder: Embedder, percentile: float = 90) -> list[Chunk]:
    """Break where the cosine distance between adjacent sentences is unusually high."""
    sents = _sentence_spans(text)
    if len(sents) < 3:
        return _to_chunks(text, _pack(_expand_long(text, sents, size), size, 0))
    vecs = embedder.embed([text[s:e] for s, e in sents])
    dists = 1.0 - np.sum(vecs[:-1] * vecs[1:], axis=1)
    threshold = np.percentile(dists, percentile)
    groups: list[list[Span]] = [[sents[0]]]
    for i, d in enumerate(dists):
        if d > threshold:
            groups.append([])
        groups[-1].append(sents[i + 1])
    spans: list[Span] = []
    for g in groups:  # a topic group that exceeds `size` is split by packing
        spans.extend(_pack(_expand_long(text, g, size), size, 0))
    return _to_chunks(text, spans)


def parent_child_chunks(text: str, cfg: ChunkConfig) -> list[Chunk]:
    parents = recursive_chunks(text, cfg.parent_size, 0, level="parent")
    out = list(parents)
    for pi, p in enumerate(parents):
        out.extend(recursive_chunks(text, cfg.chunk_size, cfg.overlap, p.start, p.end, "child", pi))
    return out


def chunk_text(text: str, cfg: ChunkConfig, embedder: Embedder | None = None) -> list[Chunk]:
    match cfg.strategy:
        case "fixed":
            return fixed_chunks(text, cfg.chunk_size, cfg.overlap)
        case "recursive":
            return recursive_chunks(text, cfg.chunk_size, cfg.overlap)
        case "sentence":
            return sentence_chunks(text, cfg.chunk_size, cfg.overlap)
        case "semantic":
            if embedder is None:
                raise ValueError("semantic chunking requires an embedder")
            return semantic_chunks(text, cfg.chunk_size, embedder, cfg.breakpoint_percentile)
        case "parent_child":
            return parent_child_chunks(text, cfg)
    raise ValueError(f"Unknown strategy {cfg.strategy}")