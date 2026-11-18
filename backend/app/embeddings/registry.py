from dataclasses import dataclass
from functools import lru_cache

from app.embeddings.base import Embedder
from app.embeddings.hashing import HashingEmbedder
from app.embeddings.st_embedder import SentenceTransformerEmbedder

_BGE_QUERY = "Represent this sentence for searching relevant passages: "


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str          # "sentence-transformers" | "hashing"
    hf_id: str | None
    dim: int
    metric: str = "cosine"
    query_prefix: str = ""
    description: str = ""


CATALOG: dict[str, ModelSpec] = {s.name: s for s in [
    ModelSpec("hashing-bow", "hashing", None, 256,
              description="Lexical hashed bag-of-words baseline. Not semantic. Also the test mock."),
    ModelSpec("all-MiniLM-L6-v2", "sentence-transformers", "sentence-transformers/all-MiniLM-L6-v2", 384,
              description="Small general-purpose model, fast."),
    ModelSpec("bge-small-en-v1.5", "sentence-transformers", "BAAI/bge-small-en-v1.5", 384,
              query_prefix=_BGE_QUERY, description="Small retrieval-tuned model."),
    ModelSpec("bge-base-en-v1.5", "sentence-transformers", "BAAI/bge-base-en-v1.5", 768,
              query_prefix=_BGE_QUERY, description="Larger retrieval-tuned model, slower, 768 dims."),
]}


@lru_cache(maxsize=None)
def get_embedder(name: str) -> Embedder:
    spec = CATALOG.get(name)
    if spec is None:
        raise ValueError(f"Unknown embedding model '{name}'. Available: {', '.join(CATALOG)}")
    if spec.provider == "hashing":
        return HashingEmbedder(spec.dim)
    return SentenceTransformerEmbedder(spec.name, spec.hf_id, spec.dim, spec.query_prefix)