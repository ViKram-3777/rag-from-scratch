import hashlib
import re

import numpy as np


class HashingEmbedder:
    """Deterministic hashed bag-of-words vectors.

    LEXICAL, NOT SEMANTIC: it only captures shared words. It exists so semantic
    chunking can run and be tested before real embedding models arrive in Phase 3.
    """

    name = "hashing-bow"

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float64)
        for i, t in enumerate(texts):
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "big")
                out[i, h % self.dim] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return np.divide(out, norms, out=np.zeros_like(out), where=norms > 0)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]