"""Small persistent vector store (numpy cosine search + metadata filtering).
Interface is tiny (add / delete_doc / search) so it can be swapped for Chroma / FAISS / pgvector."""
import json
from pathlib import Path

import numpy as np

from ..ingestion.chunking import Chunk
from .embeddings import Embedder


class VectorStore:
    def __init__(self, path: Path, embedder: Embedder):
        self.dir = Path(path)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self.chunks: list[Chunk] = []
        self.matrix: np.ndarray | None = None
        self._load()

    # ---- persistence
    def _load(self):
        meta, vec = self.dir / "chunks.json", self.dir / "vectors.npy"
        if meta.exists() and vec.exists():
            self.chunks = [Chunk(**c) for c in json.loads(meta.read_text())]
            self.matrix = np.load(vec)

    def _save(self):
        (self.dir / "chunks.json").write_text(json.dumps([c.__dict__ for c in self.chunks]))
        if self.matrix is not None:
            np.save(self.dir / "vectors.npy", self.matrix)

    # ---- ops
    def add(self, chunks: list[Chunk]):
        if not chunks:
            return
        vecs = self.embedder.embed([c.text for c in chunks])
        self.matrix = vecs if self.matrix is None or len(self.chunks) == 0 else np.vstack([self.matrix, vecs])
        self.chunks.extend(chunks)
        self._save()

    def delete_doc(self, doc: str) -> int:
        keep = [i for i, c in enumerate(self.chunks) if c.metadata.get("doc") != doc]
        removed = len(self.chunks) - len(keep)
        if removed:
            self.chunks = [self.chunks[i] for i in keep]
            self.matrix = self.matrix[keep] if keep else None
            if not keep:
                (self.dir / "vectors.npy").unlink(missing_ok=True)
            self._save()
        return removed

    def docs(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for c in self.chunks:
            d = out.setdefault(c.metadata["doc"], {"doc_type": c.metadata.get("doc_type"), "chunks": 0})
            d["chunks"] += 1
        return out

    @staticmethod
    def _match(meta: dict, filters: dict | None) -> bool:
        for k, v in (filters or {}).items():
            allowed = v if isinstance(v, (list, tuple, set)) else [v]
            if meta.get(k) not in allowed:
                return False
        return True

    def search(self, query: str, k: int = 6, filters: dict | None = None) -> list[tuple[Chunk, float]]:
        if self.matrix is None or not self.chunks:
            return []
        q = self.embedder.embed([query])[0]
        scores = self.matrix @ q
        order = np.argsort(-scores)
        hits = []
        for i in order:
            if scores[i] <= 0:
                break
            if self._match(self.chunks[i].metadata, filters):
                hits.append((self.chunks[i], float(scores[i])))
                if len(hits) >= k:
                    break
        return hits
