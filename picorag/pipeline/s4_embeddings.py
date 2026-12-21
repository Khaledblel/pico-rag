"""Step 4, embeddings: BAAI/bge-m3 through sentence-transformers, on the CPU."""
from __future__ import annotations

import functools

import numpy as np
from sentence_transformers import SentenceTransformer


@functools.cache
def model(name: str) -> SentenceTransformer:
    return SentenceTransformer(name, device="cpu")


def embed(texts: list[str], name: str, progress: bool = False) -> np.ndarray:
    return model(name).encode(texts, batch_size=16, normalize_embeddings=True,
                              convert_to_numpy=True, show_progress_bar=progress)
