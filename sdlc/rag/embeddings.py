"""Explicit embedding backends and persistent compatibility descriptors."""
import hashlib
import re
from pathlib import Path
from abc import ABC, abstractmethod

import numpy as np


def normalize(vectors):
    vectors = np.asarray(vectors, dtype="float32")
    if vectors.ndim != 2 or not np.isfinite(vectors).all():
        raise ValueError("Embedder returned invalid vectors")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


def embedding_text(chunk):
    path = chunk.metadata.get("heading_path") or [chunk.metadata.get("section", "")]
    return " > ".join(path) + "\n" + chunk.text


class Embedder(ABC):
    @abstractmethod
    def embed(self, texts): ...

    @property
    @abstractmethod
    def signature(self): ...


class HashingEmbedder(Embedder):
    def __init__(self, dim=4096):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.dim = dim
        self.vec = HashingVectorizer(n_features=dim, ngram_range=(1, 2), alternate_sign=False,
                                     norm="l2", stop_words="english", lowercase=True)

    @property
    def signature(self):
        return {"backend": "hashing", "model": "hashing-word-ngrams-v1", "dimensions": self.dim,
                "normalized": True, "input_format": "heading-path-v1"}

    def embed(self, texts):
        return self.vec.transform(texts).toarray().astype("float32")


class SBERTEmbedder(Embedder):
    def __init__(self, model, revision=None, batch_size=32):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise ValueError("Install sentence-transformers before selecting EMBEDDING_BACKEND=sbert") from error
        self.model_name, self.revision, self.batch_size = model, revision, batch_size
        self.model = SentenceTransformer(model, revision=revision)
        first = self.model[0]
        config = getattr(getattr(first, "auto_model", None), "config", None)
        self.resolved_revision = getattr(config, "_commit_hash", None)
        if self.resolved_revision is None and Path(model).is_dir():
            digest = hashlib.sha256()
            for file in sorted(Path(model).rglob("*")):
                if file.is_file() and file.suffix in {".json", ".bin", ".safetensors", ".model", ".txt"}:
                    digest.update(str(file.relative_to(model)).encode("utf-8"))
                    with file.open("rb") as stream:
                        for block in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(block)
            self.resolved_revision = "local-" + digest.hexdigest()
        if self.resolved_revision is None and revision and re.fullmatch(r"[0-9a-fA-F]{40,64}", revision):
            self.resolved_revision = revision
        if self.resolved_revision is None:
            raise ValueError("Cannot identify semantic model revision. Set SBERT_REVISION to an immutable commit id.")

    @property
    def signature(self):
        return {"backend": "sbert", "model": self.model_name, "revision": self.resolved_revision,
                "dimensions": self.model.get_sentence_embedding_dimension(), "normalized": True,
                "input_format": "heading-path-v1", "pooling": "mean-window-v1"}

    def embed(self, texts):
        # Pool long inputs over tokenizer windows instead of silently dropping the tail.
        windows, counts = [], []
        capacity = self.model.max_seq_length - self.model.tokenizer.num_special_tokens_to_add(pair=False)
        if capacity < 1:
            raise ValueError("Semantic model has an invalid maximum sequence length")
        for text in texts:
            ids = self.model.tokenizer.encode(text, add_special_tokens=False)
            parts = [ids[i:i + capacity] for i in range(0, len(ids), capacity)] or [[]]
            windows.extend(self.model.tokenizer.decode(part, skip_special_tokens=True) for part in parts)
            counts.append(len(parts))
        vectors = normalize(self.model.encode(windows, normalize_embeddings=True, batch_size=self.batch_size))
        result, offset = [], 0
        for count in counts:
            result.append(vectors[offset:offset + count].mean(axis=0))
            offset += count
        return normalize(result)


def get_embedder(settings):
    if settings.embedding_backend == "hashing":
        return HashingEmbedder(settings.hashing_dimensions)
    if settings.embedding_backend == "sbert":
        return SBERTEmbedder(settings.sbert_model, settings.sbert_revision, settings.embedding_batch_size)
    raise ValueError(f"Unsupported embedding backend: {settings.embedding_backend!r}")
