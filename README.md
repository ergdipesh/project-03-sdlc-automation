# AI-Powered SDLC Automation System (Module 18)

Upload BRD/PRD/Test docs → agentic RAG → **User Stories + Acceptance Criteria + Test Cases**, each traceable to the
source document/section/page, with a coverage check, refinement loop, memory, Jira/TestRail connectors, API and UI.

## Architecture
```
Docs (PDF/DOCX/MD/TXT) → parsers → structure-aware chunking → embeddings → vector store (+metadata)
                                                                              │
Query ─► Retriever (semantic search + metadata filters + [S1] citation labels, context budget)
                                                                              ▼
Coordinator ─► UserStoryAgent ─► TestCaseAgent ─► coverage check ─► RefinementAgent (loop, max N rounds)
     │  SharedState (blackboard) · ShortTermMemory (window) · LongTermMemory (feedback/conventions, recalled per run)
     ▼
RunResult (JSON) ─► CSV export ─► Jira (stories) / TestRail (test cases) / mock connector
```
Key design choices
- **Traceability:** LLM cites `S1..Sn`; labels are mapped back to chunk ids, hallucinated citations are dropped; stories without a valid source are discarded.
- **Coverage gate:** every acceptance criterion must be covered by ≥1 test; gaps are fed to the RefinementAgent.
- **Context control:** retrieved text capped by `context_char_budget`; short-term memory trimmed by size.
- **Swappable parts:** LLM (`mock|anthropic|openai`), embeddings (`hashing|sbert`), vector store (tiny interface; swap for Chroma/FAISS/pgvector).

## Quick start
```bash
pip install -r requirements.txt
cp .env.example .env            # set LLM_PROVIDER=anthropic + ANTHROPIC_API_KEY for real quality
python cli.py ingest sample_docs/sample_brd.md
python cli.py generate "loan application validation"
pytest -q                        # runs fully offline with the mock LLM

uvicorn sdlc.api:app --reload    # API docs at http://localhost:8000/docs
streamlit run app_streamlit.py   # UI
docker compose up --build        # API :8000 + UI :8501
```
Tip: for better retrieval, `pip install sentence-transformers` and set `EMBEDDING_BACKEND=sbert`.

## Status / honest notes
- Tested end to end offline (7 tests) using the **MockLLM**, which is a simple heuristic: it proves the plumbing, not the quality. Use a real LLM for real output.
- Jira/TestRail connectors follow the public REST APIs but were **not run against live instances**; try a sandbox project first. Default target is the mock connector (writes to `data/exports/`).
- Default embeddings are hashed n-grams (lexical), fine for demos; use sbert for true semantic search.
- No auth on the API yet; add it before exposing it beyond localhost.

## Layout
`sdlc/ingestion` parsing+chunking · `sdlc/rag` embeddings, store, retriever · `sdlc/agents` agents+coordinator ·
`sdlc/memory.py` · `sdlc/integrations` · `sdlc/api.py` · `app_streamlit.py` · `cli.py` · `tests/`
