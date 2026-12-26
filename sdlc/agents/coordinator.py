"""Coordinator: orchestrates RAG -> UserStoryAgent -> TestCaseAgent -> (coverage check <-> RefinementAgent loop)."""
import json
import uuid

from ..config import Settings
from ..llm import get_llm
from ..memory import LongTermMemory, SharedState, ShortTermMemory
from ..models import RunResult
from ..rag.embeddings import get_embedder
from ..rag.retriever import Retriever
from ..rag.vectorstore import VectorStore
from .refinement import RefinementAgent
from .test_case import TestCaseAgent
from .user_story import UserStoryAgent


def compute_coverage(stories, cases) -> dict:
    covered = {(c.story_id, i) for c in cases for i in c.covers}
    uncovered = [{"story_id": s.id, "criterion_index": i, "criterion": crit}
                 for s in stories for i, crit in enumerate(s.acceptance_criteria) if (s.id, i) not in covered]
    total = sum(len(s.acceptance_criteria) for s in stories)
    return {"criteria_total": total, "criteria_covered": total - len(uncovered),
            "percent": round(100 * (total - len(uncovered)) / total, 1) if total else 0.0, "uncovered": uncovered}


class Coordinator:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or Settings()
        self.embedder = get_embedder(self.s)
        self.store = VectorStore(self.s.data_dir / "index", self.embedder)
        self.retriever = Retriever(self.store, self.s.context_char_budget)
        self.long = LongTermMemory(self.s.data_dir / "long_term_memory.json", self.embedder)
        self.llm = get_llm(self.s)
        (self.s.data_dir / "runs").mkdir(exist_ok=True)

    def run(self, query: str, max_stories: int = 8, k: int = 8, filters: dict | None = None,
            max_refine_rounds: int = 2) -> RunResult:
        state, short = SharedState(), ShortTermMemory()
        state["query"] = query
        hits = self.retriever.retrieve(query, k=k, filters=filters)
        if not hits:
            raise ValueError("No relevant documents found. Upload BRD/PRD docs first or broaden the query/filters.")
        context = Retriever.format_context(hits)
        labels = {h.label: h.chunk.id for h in hits}
        state["citations"] = {h.chunk.id: h.ref for h in hits}

        us_agent = UserStoryAgent(self.llm, short, self.long)
        tc_agent = TestCaseAgent(self.llm, short, self.long)
        rf_agent = RefinementAgent(self.llm, short, self.long)

        state["stories"] = us_agent.run(context, labels, max_stories, query)
        if not state["stories"]:
            raise ValueError("The model produced no grounded user stories from the retrieved context.")
        state["test_cases"] = tc_agent.run(state["stories"], context)
        state["notes"] = []

        for rnd in range(max_refine_rounds):
            state["coverage"] = compute_coverage(state["stories"], state["test_cases"])
            if not state["coverage"]["uncovered"]:
                break
            stories, extra, notes = rf_agent.run(state["stories"], state["test_cases"],
                                                 state["coverage"]["uncovered"], context)
            state["stories"], state["test_cases"] = stories, state["test_cases"] + extra
            state["notes"] += [f"Round {rnd + 1}: {n}" for n in notes]
        state["coverage"] = compute_coverage(state["stories"], state["test_cases"])

        result = RunResult(run_id=uuid.uuid4().hex[:8], query=query, stories=state["stories"],
                           test_cases=state["test_cases"], coverage=state["coverage"], notes=state["notes"],
                           citations=state["citations"])
        (self.s.data_dir / "runs" / f"{result.run_id}.json").write_text(result.model_dump_json(indent=2))
        self.long.remember(f"Run for '{query}' produced {len(result.stories)} stories, "
                           f"{len(result.test_cases)} tests, {result.coverage['percent']}% coverage.", kind="run")
        return result

    def load_run(self, run_id: str) -> RunResult:
        return RunResult(**json.loads((self.s.data_dir / "runs" / f"{run_id}.json").read_text()))

    def ingest_file(self, path, doc_type: str = "BRD", name: str | None = None) -> int:
        from pathlib import Path

        from ..ingestion.chunking import chunk_sections
        from ..ingestion.parsers import parse_document

        path = Path(path)
        name = name or path.name
        self.store.delete_doc(name)  # re-upload replaces old version
        chunks = chunk_sections(parse_document(path), name, doc_type, self.s.chunk_words, self.s.chunk_overlap)
        self.store.add(chunks)
        return len(chunks)
