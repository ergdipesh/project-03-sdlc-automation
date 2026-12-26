"""Embedders. Default 'hashing' needs no model download (stateless, works offline).
Switch to sentence-transformers with EMBEDDING_BACKEND=sbert for real semantic quality."""
from abc import ABC, abstractmethod

import numpy as np

from ..config import Settings


class Embedder(ABC):
    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder(Embedder):
    def __init__(self, dim: int = 4096):
        from sklearn.feature_extraction.text import HashingVectorizer

        self.vec = HashingVectorizer(n_features=dim, ngram_range=(1, 2), alternate_sign=False,
                                     norm="l2", stop_words="english", lowercase=True)

    def embed(self, texts):
        return self.vec.transform(texts).toarray().astype("float32")


class SBERTEmbedder(Embedder):
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model)

    def embed(self, texts):
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype="float32")


def get_embedder(s: Settings) -> Embedder:
    if s.embedding_backend == "sbert":
        return SBERTEmbedder(s.sbert_model)
    if s.embedding_backend == "hashing":
        return HashingEmbedder()
    raise ValueError(f"Unsupported embedding backend: {s.embedding_backend!r}")
