import pytest

from app.chunking.config import ChunkConfig
from app.chunking.strategies import chunk_text, fixed_chunks, recursive_chunks, sentence_chunks
from app.embeddings.hashing import HashingEmbedder

LONG = " ".join(f"Sentence number {i} talks about retrieval and chunking." for i in range(120))


@pytest.mark.parametrize("strategy", ["fixed", "recursive", "sentence"])
def test_size_limit_offsets_and_coverage(strategy):
    cfg = ChunkConfig(strategy=strategy, chunk_size=300, overlap=60)
    chunks = chunk_text(LONG, cfg)
    assert len(chunks) > 3
    assert all(len(c.text) <= 300 for c in chunks)
    assert all(LONG[c.start:c.end] == c.text for c in chunks)       # offsets are exact
    assert chunks[0].start == 0 and chunks[-1].end == len(LONG)      # nothing dropped
    assert all(b.start <= a.end for a, b in zip(chunks, chunks[1:]))  # no gaps between chunks


def test_fixed_overlap_is_applied():
    chunks = fixed_chunks("x" * 1000, 200, 50)
    assert chunks[1].start == 150 and chunks[0].end == 200


def test_overlap_validation():
    with pytest.raises(ValueError):
        ChunkConfig(chunk_size=200, overlap=200)
    with pytest.raises(ValueError):
        ChunkConfig(strategy="parent_child", chunk_size=500, parent_size=400)


def test_recursive_respects_paragraph_boundaries():
    p = ("word " * 12).strip()  # 59 chars
    text = f"{p}\n\n{p}\n\n{p}"
    chunks = recursive_chunks(text, 130, 0)
    assert [c.text for c in chunks] == [f"{p}\n\n{p}", p]


def test_sentence_chunks_never_split_mid_sentence_when_they_fit():
    chunks = sentence_chunks("First one here. Second one here. Third one here.", 35, 0)
    assert all(c.text.endswith(".") for c in chunks)


def test_semantic_breaks_at_topic_change():
    cats = [f"The cat {v} on the warm sofa." for v in ["sleeps", "purrs", "rests", "naps", "dozes", "lounges"]]
    dbs = [f"The query planner {v} the postgres index scan." for v in ["picks", "chooses", "selects", "uses", "prefers", "favors"]]
    text = " ".join(cats + dbs)
    chunks = chunk_text(text, ChunkConfig(strategy="semantic", chunk_size=2000, overlap=0), HashingEmbedder())
    assert len(chunks) >= 2
    assert not any("cat" in c.text and "postgres" in c.text for c in chunks)


def test_semantic_requires_embedder():
    with pytest.raises(ValueError):
        chunk_text(LONG, ChunkConfig(strategy="semantic"))


def test_parent_child_structure():
    cfg = ChunkConfig(strategy="parent_child", chunk_size=200, overlap=20, parent_size=800)
    chunks = chunk_text(LONG, cfg)
    parents = [c for c in chunks if c.level == "parent"]
    children = [c for c in chunks if c.level == "child"]
    assert parents and len(children) > len(parents)
    assert all(len(p.text) <= 800 for p in parents) and all(len(c.text) <= 200 for c in children)
    for c in children:
        p = chunks[c.parent_index]
        assert p.level == "parent" and p.start <= c.start and c.end <= p.end