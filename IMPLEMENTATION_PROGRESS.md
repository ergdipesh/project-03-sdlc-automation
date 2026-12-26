# Local SDLC workbench implementation

Implemented sequentially on top of the existing ingestion/RAG pipeline:

- [x] Preserve structured parsing, Excel/OCR options, model compatibility, RRF, source versions and RAG evaluation.
- [x] Centralized prompts, strict outputs, retry ownership, token limits and generation telemetry.
- [x] Separate semantic quality agent; mock semantic status stays unverified.
- [x] Project isolation and safe atomic JSON persistence with Windows read/write coordination.
- [x] Bounded local jobs, durable progress and restart interruption status.
- [x] Artifact editing/version history, optimistic revisions, approvals/rejections and stale-test removal.
- [x] Traceability matrix, requirement/criterion gaps, targeted regeneration and source change impact.
- [x] Approval-only real/mock publishing, durable intent, cross-run deduplication and manual uncertainty reconciliation.
- [x] Separate project-scoped local mock Jira and mock TestRail JSON stores; generic mock connector retained.
- [x] React/TypeScript workbench and same-origin FastAPI static serving; Streamlit retained.
- [x] Offline end-to-end project workflow and mocked Jira/TestRail REST contract tests.
- [x] README, environment configuration and offline agent evaluation command.

## Latest local verification (2026-12-26)

- All 250 pytest tests passed in 40.66 seconds, including destination changes for Jira
  and TestRail, switching back, and reconciliation of uncertain legacy publications.
- Python compilation, TypeScript checks, Vite production build and Git whitespace checks passed.
- Verified that Git tracks only `data/.gitkeep` under `data/` and all 30 previously tracked
  runtime files remain on disk.
- REST tests used mocked responses. Live publishing and browser checks were not run in this pass.

RAG results remain in evaluation/results.json;
agent results are generated with cli.py evaluate-agents. Native OCR, real model weights, live external
instances and browser automation are separate unverified integration surfaces. No cloud deployment,
PostgreSQL, pgvector, Redis, Celery or external vector database was added.

## Earlier manual checks

Browser verification passed for
project creation, Markdown ingestion, generation, approval and separate mock Jira/TestRail
publishing through the React workbench. API verification also passed ingestion, generation,
approval and separate mock publishing for one offline project. Offline agent evaluation
covered all 11 sample requirements with 100% evidence groundedness and mapped criterion
coverage; semantic judgments remain unverified in mock mode.
