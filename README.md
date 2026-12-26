# AI-Powered SDLC Automation System (Module 18)

Upload BRD/PRD/Test documents and extract **original requirements + review findings** before
creating **User Stories + Acceptance Criteria + Test Cases**. Requirements retain stable ids,
source document/section/page/chunk metadata, and supporting evidence. The implementation uses
plain Python agents and the existing local RAG store, API, CLI and Streamlit UI.

## Architecture
```text
PDF / DOCX / Markdown / Text -> parsing -> chunks + metadata -> embeddings -> local vector store
                                                                         |
                query mode: retrieved chunks | document mode: all selected chunks
                                                                         |
RequirementExtractionAgent -> grounded original requirements -> classification + review findings
                                                                         |
                         requirements -> UserStoryAgent -> TestCaseAgent
                                                                         |
                 validated mapping coverage <-> bounded RefinementAgent rounds
                                                                         |
RunResult JSON: requirements + findings + stories + criteria + tests + requirement traceability
                                                                         |
                 CSV export / Jira stories / TestRail cases / explicit mock connector
```
SharedState and ShortTermMemory are per run; LongTermMemory recalls feedback and team conventions.

Key design choices
- **Traceability:** LLM cites `S1..Sn`; labels are mapped back to chunk ids, hallucinated citations are dropped; stories without a valid source are discarded.
- **Coverage gate:** every acceptance criterion must be covered by ≥1 test; gaps are fed to the RefinementAgent.
- **Context control:** retrieved text capped by `context_char_budget`; short-term memory trimmed by size.
- **Swappable parts:** LLM (`mock|anthropic|openai`), embeddings (`hashing|sbert`), vector store (tiny interface; swap for Chroma/FAISS/pgvector).

## Quick start (PowerShell)
```powershell
uv venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
Copy-Item .env.example .env   # mock runs offline; configure a real provider explicitly when ready
.venv\Scripts\Activate.ps1

python cli.py ingest sample_docs/sample_brd.md
python cli.py generate "loan application validation"    # existing query command still works
python cli.py extract --doc sample_brd.md                 # complete extraction + analysis
python cli.py generate --mode document --doc sample_brd.md --max-stories 20
pytest -q --basetemp=.pytest-tmp-local

uvicorn sdlc.api:app --reload    # API docs: http://localhost:8000/docs
# In a second terminal with the same environment:
streamlit run app_streamlit.py  # UI: http://localhost:8501
```

Docker remains available with `docker compose up --build` (API :8000, UI :8501).
For SBERT retrieval, install `sentence-transformers` into the same environment and set
`EMBEDDING_BACKEND=sbert`; rebuild existing indexes when changing embedding backends.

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

Refinement preserves every original story, its order, id, sources, priority, requirement links, criterion ids and exact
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

## Requirements-first workflow

### 1. Extract and classify original statements

`RequirementExtractionAgent` processes each selected source chunk and validates the response
against Pydantic schemas. Categories are `functional`, `non_functional`, `business_rule`, and
`constraint`. Requirement text must be a verbatim excerpt contained in the supporting evidence,
and the evidence must exist in the source chunk. Unsupported excerpts are discarded with a note.
Extraction preserves source wording; parser/chunker whitespace normalization still applies.

Each requirement contains:

| Field | Meaning |
| --- | --- |
| `id` | `REQ-` + SHA-256 of document id, section title and original statement with normalized whitespace |
| `text` | Original statement, including a source reference such as `FR-1` when present |
| `category` | One of the four requirement categories |
| `sources` | Document id/name/type, section, page, chunk id and verbatim supporting evidence |
| `sources[].section_index`, `start_word` | Source position used to distinguish repeated occurrences from chunk overlap |

Requirement ids remain stable across repeated extraction and re-ingestion when document identity,
section and statement are unchanged. They do not depend on classification, query, model output
order or chunk revision UUID. Renaming a document/section or changing the statement changes its id.
Different documents retain different requirement ids even when their statements match.

Overlap copies of the same statement share one logical requirement record with all evidence
locations. Truly repeated identical statements in one section also retain all source positions
and receive a duplicate finding. Different source reference labels or different document/section
identities remain separate requirements; analysis never silently deletes or reconciles them.
Legacy indexes remain readable, but re-ingestion is needed to add positional metadata for
within-section occurrence detection.

### 2. Review findings without changing requirements

The agent reports `ambiguous`, `incomplete`, `conflicting`, and `duplicate` findings. Each has
its own id, affected requirement ids, description, detector (`rule` or configured `llm`), and
`status="needs_review"`. Unknown requirement references are rejected with a note. Exact duplicate
wording is checked locally; model analysis also reviews semantic issues. The mock uses simple
English patterns, including vague terms, TBDs, opposing obligations and different numeric limits.
Different numeric limits are potential conflicts for review, not proven logical contradictions.

Requirements and findings are separate data. Analysis does not rewrite, complete, remove or resolve
requirements. Analysis reviews bounded batches and every pair of batches, including statements
from different documents. With B batches this takes B*(B+1)/2 model calls, so large document sets
can be slow/costly. `analyze=false` / `--no-analyze` skips analysis during standalone extraction;
`analysis_performed` in the extraction report records that choice.

`sample_docs/requirements_review.md` is a deliberately problematic PRD exercise with all four
categories, duplicate statements, opposing obligations, vague wording and incomplete requirements.
The original `sample_brd.md` remains a working example.

### 3. Generate from requirements and keep explicit links

Generation always extracts and analyzes requirements before invoking the story agent. Story prompts
receive the structured extracted requirements. Unknown requirement ids and unsupported story
citations are rejected. Every criterion has one or more requirement links.

| Relationship | Stored fields |
| --- | --- |
| Requirement -> source evidence | `Requirement.sources` |
| User story -> requirements | `UserStory.requirement_ids` |
| Acceptance criterion -> requirements | `UserStory.criterion_requirement_ids[i]`, matching `acceptance_criteria[i]` |
| Acceptance criterion identity | `UserStory.criterion_ids[i]`, for example `US-001-AC-001` |
| Test case -> story and criteria | `story_id`, existing zero-based `covers`, and explicit `criterion_ids` |
| Test case -> requirements | `requirement_ids`, derived by the server from the criteria the case maps to |

Story, criterion and test ids are scoped to a run; requirement ids are stable across runs.
Refinement cannot change requirement associations, criterion ids, criterion order or original
requirements. It reuses bounded generation groups and allocates unique test ids across groups.
The existing Step 1 preservation and malformed-response safeguards remain in effect.

### 4. Choose complete processing or a query scope

- **Query mode:** the existing query, top-k, metadata filters and retrieved-text budget select
  source chunks. All requirements found in that retrieved scope are retained; the story prompt
  also receives the query. This does not establish whole-document completeness.
- **Document mode:** process every chunk of the selected document/type, or all ingested documents
  when no filter is supplied. There is no retrieval top-k truncation. Extraction and analysis use
  multiple bounded calls; oversized individual requirements are rejected explicitly rather than
  silently truncated. Omit `query` in this mode.

`scope` reports the mode, query/filters, number of processed chunks, number of selected document
chunks and whether all selected chunks were processed. Processing all chunks does not guarantee
that the model identified every requirement. Long requirements split across chunk boundaries,
complex tables, and scanned PDFs remain limitations; there is no OCR.

`max_stories` remains a total run limit (1-20). It does not truncate extracted requirements.
Unrepresented requirements remain in the saved result and coverage report with an explanatory
note. Standalone extraction reports can be downloaded/saved; generation saves the full requirement
and analysis snapshot inside the existing `data/runs/<run_id>.json` file.

### 5. Read requirement coverage correctly

`RunResult.requirement_coverage` reports:

- `requirements_total`, `requirements_with_stories`, and `requirements_with_tests`.
- `requirements_without_stories` and `requirements_without_tests`, containing requirement ids.
- `story_percent` and `test_percent`, relative to extracted requirements in the reported scope.
- `traceability`, linking each requirement to story ids, criterion ids and valid mapped test ids.
- Per requirement, `tested_criterion_ids` and `all_mapped_criteria_tested` distinguish at least one
  mapped test from tests mapped to every associated generated criterion.

Tests pass the same structural, source, index, explicit-link and lexical relevance gate as the
existing criterion coverage calculation. Orphaned/invalid tests and tampered requirement/criterion
links do not count. A test for one criterion does not automatically cover every requirement of its
story. Both coverage reports explicitly state that semantic verification has not been performed.

### API examples

`POST /requirements/extract` defaults to complete-document processing:

```json
{"mode":"document","doc":"requirements_review.md","analyze":true}
```

For query extraction:

```json
{"mode":"query","query":"guest checkout","k":3,"doc_type":"PRD"}
```

`POST /requirements/analyze` accepts `{"requirements": [...]}` from a saved extraction report
and returns the unchanged requirements plus findings. It also supports analysis of a caller-provided,
schema-valid requirement list; it does not re-ingest or overwrite indexed documents.

`POST /generate` still accepts `{"query":"login","max_stories":6}`. Complete generation uses:

```json
{"mode":"document","doc":"requirements_review.md","max_stories":20,"max_refine_rounds":2}
```

The existing run endpoint returns all new artifacts. CSV export kinds now include `requirements`,
`findings` and `traceability` alongside `stories` and `test_cases`. Existing saved runs without the
new fields remain readable with empty requirement artifacts.

### CLI and Streamlit examples

```powershell
python cli.py ingest sample_docs/requirements_review.md --type PRD
python cli.py extract --doc requirements_review.md | Set-Content -Encoding utf8 requirements.json
python cli.py analyze requirements.json
python cli.py extract "guest checkout" --mode query --k 2 --no-analyze
python cli.py generate --mode document --doc requirements_review.md --max-stories 20
```

The Streamlit **Requirements** tab supports extraction, evidence inspection, review findings,
re-analysis and JSON download. **Generate** supports query or complete-document scope and displays
requirement coverage, traceability, original requirements and linked stories/tests. **Export / Push**
retains existing connectors and includes the new CSV exports.

### Verification and remaining limits

The automated suite includes Step 1 regressions, all supported parser formats, stable ids,
source grounding, overlap vs repeated occurrences, cross-batch findings, immutable originals,
many-to-many traceability, requirement coverage gaps, batched refinement, saved-run compatibility,
API and CLI flows, and a Streamlit interaction test against the offline API client.

Mock results demonstrate the workflow rather than business-analysis quality. Real-model extraction,
classification and analysis can vary, and different extracted statement boundaries produce different
ids. Findings are review suggestions, not an exhaustive consistency proof. Lexical mapping coverage
is not semantic verification or test execution. Live providers/connectors, SBERT model downloads and
Docker deployment are not exercised. The existing single-process local-storage and unauthenticated
API limitations still apply. No new dependencies or orchestration frameworks were introduced.
