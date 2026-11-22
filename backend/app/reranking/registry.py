from dataclasses import dataclass
from functools import lru_cache

from app.reranking.base import Reranker
from app.retrieval.tokenizer import tokenize


@dataclass(frozen=True)
class RerankerSpec:
    name: str
    provider: str
    hf_id: str | None
    description: str


CATALOG: dict[str, RerankerSpec] = {s.name: s for s in [
    RerankerSpec("lexical-overlap", "local", None,
                 "Fraction of query terms found in the passage. A baseline and test double, NOT a learned model."),
    RerankerSpec("ms-marco-MiniLM-L-6-v2", "cross-encoder", "cross-encoder/ms-marco-MiniLM-L-6-v2",
                 "Small cross-encoder trained on MS MARCO (~90 MB). Fast, English."),
    RerankerSpec("bge-reranker-base", "cross-encoder", "BAAI/bge-reranker-base",
                 "Larger multilingual cross-encoder (~1.1 GB). Slower, usually more accurate."),
]}


class LexicalOverlapReranker:
    name = "lexical-overlap"

    def score(self, query: str, texts: list[str]) -> list[float]:
        terms = set(tokenize(query))
        if not terms:
            return [0.0] * len(texts)
        return [len(terms & set(tokenize(t))) / len(terms) for t in texts]


class CrossEncoderReranker:
    """Hugging Face cross-encoder run locally on CPU. Loaded lazily on first use."""

    def __init__(self, name: str, hf_id: str, max_length: int = 512) -> None:
        self.name, self.hf_id, self.max_length = name, hf_id, max_length
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.hf_id, max_length=self.max_length, device="cpu")
        return self._model

    def score(self, query: str, texts: list[str]) -> list[float]:
        scores = self._load().predict([(query, t) for t in texts], batch_size=16, show_progress_bar=False)
        return [float(s) for s in scores]


@lru_cache(maxsize=None)
def get_reranker(name: str) -> Reranker:
    spec = CATALOG.get(name)
    if spec is None:
        raise ValueError(f"Unknown reranker '{name}'. Available: {', '.join(CATALOG)}")
    if spec.provider == "local":
        return LexicalOverlapReranker()
    return CrossEncoderReranker(spec.name, spec.hf_id)