import numpy as np
import pytest

from app.embeddings.hashing import HashingEmbedder
from app.embeddings.registry import CATALOG, get_embedder
from app.embeddings.st_embedder import SentenceTransformerEmbedder


def test_hashing_embedder_is_deterministic_and_normalised():
    e = HashingEmbedder()
    a, b = e.embed(["the cat sat"]), e.embed(["the cat sat"])
    assert a.shape == (1, 256) and np.allclose(a, b) and np.isclose(np.linalg.norm(a), 1.0)
    assert np.allclose(e.embed_query("the cat sat"), a[0])


def test_hashing_embedder_similar_texts_are_closer():
    e = HashingEmbedder()
    v = e.embed(["postgres index scan", "postgres index scan planner", "cat sleeps on sofa"])
    assert v[0] @ v[1] > v[0] @ v[2]


def test_registry_unknown_model_raises():
    with pytest.raises(ValueError):
        get_embedder("does-not-exist")


def test_catalog_dimensions():
    assert CATALOG["bge-small-en-v1.5"].dim == 384 and CATALOG["bge-base-en-v1.5"].dim == 768


def test_sentence_transformer_embedder_is_lazy():
    e = SentenceTransformerEmbedder("x", "some/model", 384)  # must not download or import anything
    assert e._model is None