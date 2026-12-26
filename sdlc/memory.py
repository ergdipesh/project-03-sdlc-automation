"""Memory & context management.
- SharedState: blackboard shared by agents within ONE pipeline run.
- ShortTermMemory: rolling window of recent agent messages (trimmed by char budget).
- LongTermMemory: persistent notes (team conventions, reviewer feedback) recalled semantically in later runs."""
import json
import time
from collections import deque
from pathlib import Path

import numpy as np

from .rag.embeddings import Embedder


class SharedState(dict):
    """Plain dict blackboard: state['stories'], state['test_cases'], state['coverage'], ..."""


class ShortTermMemory:
    def __init__(self, max_items: int = 12, char_budget: int = 3000):
        self.items: deque = deque(maxlen=max_items)
        self.char_budget = char_budget

    def add(self, agent: str, content: str):
        self.items.append({"agent": agent, "content": content[:600]})

    def render(self) -> str:
        out, used = [], 0
        for it in reversed(self.items):  # newest first, stop at budget
            line = f"- {it['agent']}: {it['content']}"
            if used + len(line) > self.char_budget:
                break
            out.append(line)
            used += len(line)
        return "\n".join(reversed(out))


class LongTermMemory:
    def __init__(self, path: Path, embedder: Embedder):
        self.path, self.embedder = Path(path), embedder
        self.notes: list[dict] = json.loads(self.path.read_text()) if self.path.exists() else []

    def remember(self, text: str, kind: str = "feedback"):
        vec = self.embedder.embed([text])[0].tolist()
        self.notes.append({"text": text, "kind": kind, "ts": time.time(), "vec": vec})
        self.path.write_text(json.dumps(self.notes))

    def recall(self, query: str, k: int = 3) -> list[str]:
        if not self.notes:
            return []
        q = self.embedder.embed([query])[0]
        scored = sorted(((float(np.dot(q, np.array(n["vec"]))), n["text"]) for n in self.notes), reverse=True)
        return [t for s, t in scored[:k] if s > 0]
