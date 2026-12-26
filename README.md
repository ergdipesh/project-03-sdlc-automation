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
- The offline regression suite uses **MockLLM** and scripted responses. It checks the pipeline and failure handling, not real-model output quality.
- Jira/TestRail connectors follow the public REST APIs but were **not run against live instances**; try a sandbox project first. The explicit `mock` target writes to `data/exports/`. Unsupported integrations and missing configuration raise errors; they never silently switch to mock.
- Default embeddings are hashed n-grams (lexical), fine for demos; use sbert for true semantic search.
- No auth on the API yet; add it before exposing it beyond localhost.

## Layout
`sdlc/ingestion` parsing+chunking · `sdlc/rag` embeddings, store, retriever · `sdlc/agents` agents+coordinator ·
`sdlc/memory.py` · `sdlc/integrations` · `sdlc/api.py` · `app_streamlit.py` · `cli.py` · `tests/`

## Core correctness rules

### Coverage and refinement

`coverage.percent` and `criteria_covered` remain compatible with existing API consumers.
They describe **validated mapped coverage**, also exposed as `mapped_percent`, with
`coverage_type="validated_mapping"`. Empty steps/outcomes, invalid criterion indexes
(including booleans), missing/unrelated source ids, and orphaned story ids do not count.
Duplicate mappings count once. A per-criterion lexical check excludes plainly unrelated
steps/outcomes; the title alone cannot establish relevance.

`semantic_verification={"status":"not_performed","percent":null}` is explicit. Lexical
overlap can produce false positives and miss paraphrases. A 100% mapping score does not
prove semantic correctness, full document coverage, boundary coverage, or passing tests.
Review the generated stories and tests before use.

Refinement preserves every original story, its order, id, sources, priority and exact
acceptance-criteria list. It may clarify narrative fields and add tests. Changing,
reordering, adding or deleting criteria is rejected, along with tests attached to that
rejected revision, so existing 0-based mappings remain meaningful. Duplicate/unknown
story revisions cannot remove originals. Invalid response schemas get one retry; if
refinement still fails, the current result is retained with a note and uncovered gaps.

### Document replacement and identifiers

Parsing and chunking finish before replacement starts. Empty documents are rejected.
The store builds replacement embeddings and a new index without mutating the active
index. Metadata and vectors are staged together in `data/index/index.npz`, flushed,
and committed with a same-directory atomic rename. In-memory state changes only after
that succeeds. Parse, embedding and persistence failures preserve the previous index.
The in-process lock serializes reads and writes for a single store instance.

Legacy `chunks.json` + `vectors.npy` indexes remain readable. The first successful write
creates the new snapshot; subsequent reads prefer it, even when it is empty. Legacy files
are left intact. The local store is intended for **one backend process**; independent CLI
and API writers or multiple API workers are not coordinated. Atomic rename protection
assumes a local filesystem with atomic replacement semantics. Changing embedding backends
requires rebuilding the index and long-term-memory embeddings.

Document ids use the SHA-256 of the exact document name. Chunk ids include that document
id, a fresh UUID for each ingestion revision, and the chunk position. Names that previously
collapsed to the same slug now remain distinct; old run citations cannot accidentally
resolve to new revision chunks. Uploading the same exact name still replaces that document.

### Validation and explicit configuration

- Queries: trimmed, nonblank strings, at most 4,000 characters.
- Retrieval `k`: integer from 1 to 50.
- `max_stories`: integer from 1 to 20.
- `max_refine_rounds`: integer from 0 to 4.
- Numeric strings, booleans and fractional numbers are rejected for integer limits.
- Document types: `BRD`, `PRD`, `Test`, `Other`.
- LLM responses: Pydantic schemas validate story/test/refinement envelopes, required fields,
  nonblank text, nonempty criteria/steps/mappings, unique criteria, allowed priorities/types,
  and strict criterion indexes. Schema validation does not establish semantic correctness.
- Supported LLM providers: `mock`, `anthropic`, `openai`. Install the optional OpenAI SDK
  before selecting OpenAI. Unknown providers or embedding backends raise errors.
- Supported push targets: `mock`, `jira`, `testrail`. Real targets require their credentials;
  Jira pushes only stories and TestRail pushes only tests. TestRail section defaults to `1`.
- Invalid API requests return 422, invalid initial model output returns 502 after one retry,
  and missing integration configuration returns 400. Run ids accept new UUIDs and legacy
  eight-character hex ids.

### Regression tests

```powershell
uv venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-local
```

The suite includes the actual coordinator refinement loop (gap closure, partial story
responses, stalled refinement, exhausted retries and zero rounds), failure injection for
replacement parsing/embedding/snapshot writing/flushing/renaming, persistence reload,
legacy migration, identifier collisions, invalid coverage, API bounds and configuration
errors. All tests run offline; Anthropic/OpenAI, SBERT downloads, live Jira/TestRail and
Docker deployment are not exercised.
