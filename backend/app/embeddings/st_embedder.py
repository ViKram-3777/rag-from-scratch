import numpy as np


class SentenceTransformerEmbedder:
    """Real Hugging Face model, run locally on CPU. Loaded lazily on first use."""

    def __init__(self, name: str, hf_id: str, dim: int, query_prefix: str = "", batch_size: int = 32):
        self.name, self.hf_id, self.dim = name, hf_id, dim
        self.query_prefix, self.batch_size = query_prefix, batch_size
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(self.hf_id, device="cpu")
            actual = model.get_sentence_embedding_dimension()
            if actual != self.dim:
                raise RuntimeError(f"{self.hf_id} produces {actual}-dim vectors, catalog says {self.dim}")
            self._model = model
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = self._load().encode(texts, batch_size=self.batch_size, normalize_embeddings=True,
                                   show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([self.query_prefix + text])[0]