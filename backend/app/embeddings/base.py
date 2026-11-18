from typing import Protocol

import numpy as np


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray:
        """(n, dim) float array of L2-normalised document vectors."""
        ...

    def embed_query(self, text: str) -> np.ndarray:
        """(dim,) vector for a search query (some models use a query instruction prefix)."""
        ...