from app.retrieval.filters import build_document_filter
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.tokenizer import tokenize
from app.schemas.retrieval import MetadataFilter


def test_tokenizer_lowercases_and_drops_stopwords():
    assert tokenize("The Cat IS on the Sofa!") == ["cat", "sofa"]


def test_tokenizer_keeps_numbers_and_unicode():
    assert tokenize("Café 42 naïve_test") == ["café", "42", "naïve", "test"]


def test_rrf_scores_and_tie_break():
    out = reciprocal_rank_fusion({"dense": [1, 2, 3], "sparse": [3, 2, 1]}, k=60)
    assert [o.chunk_id for o in out] == [1, 3, 2]          # 1 and 3 tie on score, id breaks the tie
    assert abs(out[0].score - (1 / 61 + 1 / 63)) < 1e-12
    assert out[0].ranks == {"dense": 1, "sparse": 3}


def test_rrf_weights():
    out = reciprocal_rank_fusion({"a": [1], "b": [2]}, k=60, weights={"a": 2.0, "b": 1.0})
    assert [o.chunk_id for o in out] == [1, 2] and abs(out[0].score - 2 / 61) < 1e-12


def test_rrf_single_list_preserves_order():
    assert [o.chunk_id for o in reciprocal_rank_fusion({"dense": [5, 4, 9], "sparse": []})] == [5, 4, 9]


def test_filter_builder_none_without_filters():
    assert build_document_filter(None, 1) == (None, {})
    assert build_document_filter(MetadataFilter(), 1) == (None, {})


def test_filter_builder_parameterises_values():
    evil = "x'; DROP TABLE documents; --"
    sql, params = build_document_filter(MetadataFilter(file_types=[evil], meta={"author": evil}), 7)
    assert evil not in sql and "DROP" not in sql
    assert params["f_types"] == [evil.lower()] and params["mv0"] == evil and params["kb"] == 7