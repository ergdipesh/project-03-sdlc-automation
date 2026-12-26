"""Structure-aware chunking: never crosses section boundaries, keeps overlap, carries metadata."""
import re
from dataclasses import dataclass, field

from .parsers import Section


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict = field(default_factory=dict)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def chunk_sections(sections: list[Section], doc_name: str, doc_type: str = "BRD",
                   max_words: int = 160, overlap: int = 30) -> list[Chunk]:
    chunks: list[Chunk] = []
    slug = _slug(doc_name)
    for sec in sections:
        words = sec.text.split()
        if not words:
            continue
        step = max(1, max_words - overlap)
        for start in range(0, len(words), step):
            window = words[start:start + max_words]
            if len(window) < 8 and start > 0:  # drop tiny trailing fragments (already in overlap)
                break
            n = len(chunks)
            chunks.append(Chunk(
                id=f"{slug}-{n:04d}",
                text=" ".join(window),
                metadata={"doc": doc_name, "doc_type": doc_type, "section": sec.title, "page": sec.page},
            ))
            if start + max_words >= len(words):
                break
    return chunks
