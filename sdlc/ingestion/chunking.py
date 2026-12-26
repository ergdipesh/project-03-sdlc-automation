"""Structure-aware chunking: never crosses section boundaries, keeps overlap, carries metadata."""
import hashlib
import uuid
from dataclasses import dataclass, field

from .parsers import Section


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict = field(default_factory=dict)


def document_id(name: str) -> str:
    """Exact names remain replacement keys; case/punctuation are never slug-normalized."""
    return "doc-" + hashlib.sha256(name.encode("utf-8")).hexdigest()


def chunk_sections(sections: list[Section], doc_name: str, doc_type: str = "BRD",
                   max_words: int = 160, overlap: int = 30) -> list[Chunk]:
    chunks: list[Chunk] = []
    doc_id = document_id(doc_name)
    revision = uuid.uuid4().hex
    for section_index, sec in enumerate(sections):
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
                id=f"{doc_id}-{revision}-{n:04d}",
                text=" ".join(window),
                metadata={"doc": doc_name, "doc_id": doc_id, "doc_type": doc_type, "section": sec.title, "page": sec.page,
                          "section_index": section_index, "word_start": start},
            ))
            if start + max_words >= len(words):
                break
    return chunks
