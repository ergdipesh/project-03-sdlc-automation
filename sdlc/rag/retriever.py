"""Retriever: semantic search + metadata filtering + citation labels ([S1], [S2]...) for traceability."""
from dataclasses import dataclass

from ..ingestion.chunking import Chunk
from .vectorstore import VectorStore


@dataclass
class Retrieved:
    label: str  # S1, S2...
    chunk: Chunk
    score: float

    @property
    def ref(self) -> dict:
        m = self.chunk.metadata
        return {"chunk_id": self.chunk.id, "doc_id": m.get("doc_id"), "doc": m["doc"], "section": m["section"], "page": m.get("page")}


class Retriever:
    def __init__(self, store: VectorStore, char_budget: int = 12000):
        self.store, self.char_budget = store, char_budget

    def retrieve(self, query: str, k: int = 8, filters: dict | None = None) -> list[Retrieved]:
        out, used = [], 0
        for chunk, score in self.store.search(query, k=k, filters=filters):
            if used + len(chunk.text) > self.char_budget:  # context control
                break
            used += len(chunk.text)
            out.append(Retrieved(f"S{len(out) + 1}", chunk, score))
        return out

    @staticmethod
    def format_context(items: list[Retrieved]) -> str:
        return "\n".join(
            f"[{r.label}] ({r.chunk.metadata['doc']} > {r.chunk.metadata['section']}"
            f"{', p.' + str(r.chunk.metadata['page']) if r.chunk.metadata.get('page') else ''})\n{r.chunk.text}"
            for r in items
        )
