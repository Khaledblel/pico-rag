"""Local reranking: a multilingual cross-encoder through sentence-transformers on the CPU."""
from __future__ import annotations

import functools

import torch
from sentence_transformers import CrossEncoder


@functools.cache
def model(name: str) -> CrossEncoder:
    return CrossEncoder(name, max_length=512, device="cpu", activation_fn=torch.nn.Sigmoid())


def rerank(question: str, texts: list[str], name: str) -> list[float]:
    if not texts:
        return []
    scores = model(name).predict([(question, text) for text in texts], batch_size=1)
    return [float(s) for s in scores]
