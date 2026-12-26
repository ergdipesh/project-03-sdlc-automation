"""Small local vector store with one atomic snapshot for chunks and vectors.

Existing chunks.json/vectors.npy indexes are read for backward compatibility.
Writes commit index.npz before publishing in-memory state. One API process only.
"""
import json
import os
import tempfile
from pathlib import Path
from threading import RLock

import numpy as np

from ..ingestion.chunking import Chunk, document_id
from ..validation import SearchRequest
from .embeddings import Embedder


class VectorStore:
    def __init__(self, path: Path, embedder: Embedder):
        self.dir = Path(path)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self.chunks: list[Chunk] = []
        self.matrix: np.ndarray | None = None
        self._lock = RLock()
        self._load()

    def _load(self):
        snapshot = self.dir / "index.npz"
        meta, vec = self.dir / "chunks.json", self.dir / "vectors.npy"
        if snapshot.exists():
            with np.load(snapshot, allow_pickle=False) as data:
                self.chunks = [Chunk(**c) for c in json.loads(str(data["chunks"]))]
                self.matrix = data["vectors"] if self.chunks else None
        elif meta.exists() and vec.exists():
            self.chunks = [Chunk(**c) for c in json.loads(meta.read_text(encoding="utf-8"))]
            self.matrix = np.load(vec, allow_pickle=False)
        for chunk in self.chunks:
            chunk.metadata.setdefault("doc_id", document_id(chunk.metadata["doc"]))

    def _save(self, chunks, matrix):
        # Both metadata and vectors travel together; a two-file rename is not atomic.
        with tempfile.NamedTemporaryFile(dir=self.dir, suffix=".npz", delete=False) as tmp:
            staged = Path(tmp.name)
            try:
                np.savez(tmp, chunks=np.array(json.dumps([c.__dict__ for c in chunks])),
                         vectors=matrix if matrix is not None else np.empty((0, 0), dtype="float32"))
                tmp.flush()
                os.fsync(tmp.fileno())
            except BaseException:
                tmp.close()
                staged.unlink(missing_ok=True)
                raise
        try:
            os.replace(staged, self.dir / "index.npz")
        except BaseException:
            staged.unlink(missing_ok=True)
            raise

    def _commit(self, chunks, matrix):
        self._save(chunks, matrix)
        self.chunks, self.matrix = chunks, matrix

    def _embed(self, chunks):
        vectors = np.asarray(self.embedder.embed([c.text for c in chunks]), dtype="float32")
        if (vectors.ndim != 2 or vectors.shape[0] != len(chunks) or vectors.shape[1] == 0
                or not np.isfinite(vectors).all()):
            raise ValueError("Embedder returned invalid vectors")
        return vectors

    def add(self, chunks: list[Chunk]):
        if not chunks:
            return
        with self._lock:
            vectors = self._embed(chunks)
            matrix = vectors if self.matrix is None else np.vstack([self.matrix, vectors])
            self._commit(self.chunks + chunks, matrix)

    def replace_doc(self, doc: str, chunks: list[Chunk]):
        if not chunks:
            raise ValueError("Document contains no extractable text; existing document was preserved")
        with self._lock:
            vectors = self._embed(chunks)
            keep = [i for i, c in enumerate(self.chunks) if c.metadata.get("doc") != doc]
            matrix = np.vstack([self.matrix[keep], vectors]) if keep else vectors
            self._commit([self.chunks[i] for i in keep] + chunks, matrix)

    def delete_doc(self, doc: str) -> int:
        with self._lock:
            keep = [i for i, c in enumerate(self.chunks) if c.metadata.get("doc") != doc]
            removed = len(self.chunks) - len(keep)
            if removed:
                self._commit([self.chunks[i] for i in keep], self.matrix[keep] if keep else None)
            return removed

    def docs(self) -> dict[str, dict]:
        with self._lock:
            out = {}
            for chunk in self.chunks:
                info = out.setdefault(chunk.metadata["doc"], {"doc_type": chunk.metadata.get("doc_type"),
                                      "doc_id": chunk.metadata["doc_id"], "chunks": 0})
                info["chunks"] += 1
            return out

    def all_chunks(self, filters: dict | None = None) -> list[Chunk]:
        """A consistent source snapshot; full-document processing must not use top-k search."""
        with self._lock:
            return [Chunk(c.id, c.text, c.metadata.copy()) for c in self.chunks if self._match(c.metadata, filters)]

    @staticmethod
    def _match(meta: dict, filters: dict | None) -> bool:
        return all(meta.get(k) in (v if isinstance(v, (list, tuple, set)) else [v])
                   for k, v in (filters or {}).items())

    def search(self, query: str, k: int = 6, filters: dict | None = None) -> list[tuple[Chunk, float]]:
        req = SearchRequest(query=query, k=k)
        with self._lock:
            if self.matrix is None or not self.chunks:
                return []
            scores = self.matrix @ self.embedder.embed([req.query])[0]
            hits = []
            for i in np.argsort(-scores):
                if scores[i] <= 0:
                    break
                if self._match(self.chunks[i].metadata, filters):
                    hits.append((self.chunks[i], float(scores[i])))
                    if len(hits) >= req.k:
                        break
            return hits
