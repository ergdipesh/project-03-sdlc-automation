"""FastAPI backend. Run: uvicorn sdlc.api:app --reload"""
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, Path as PathParam, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .agents.base import LLMResponseError
from .agents.coordinator import Coordinator
from .ingestion.chunking import document_id
from .integrations.base import to_csv
from .integrations.factory import get_connector
from .models import Text
from .validation import DocType, GenerateRequest, SearchRequest

app = FastAPI(title="AI SDLC Automation", version="1.0")
coord = Coordinator()


SearchReq = SearchRequest
GenerateReq = GenerateRequest
RunId = Annotated[str, PathParam(pattern=r"^(?:[a-f0-9]{8}|[a-f0-9]{32})$")]


class PushReq(BaseModel):
    run_id: Annotated[str, Field(pattern=r"^(?:[a-f0-9]{8}|[a-f0-9]{32})$")]
    target: Literal["mock", "jira", "testrail"] = "mock"  # mock | jira | testrail


class FeedbackReq(BaseModel):
    text: Text


@app.get("/health")
def health():
    return {"status": "ok", "llm": coord.s.llm_provider, "embeddings": coord.s.embedding_backend}


@app.post("/documents")
def upload(file: UploadFile = File(...), doc_type: DocType = Form("BRD")):
    if not file.filename or not file.filename.strip():
        raise HTTPException(400, "A document filename is required")
    suffix = Path(file.filename).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
    try:
        n = coord.ingest_file(tmp.name, doc_type, name=file.filename)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return {"doc": file.filename, "doc_type": doc_type, "chunks": n,
            "doc_id": document_id(file.filename)}


@app.get("/documents")
def list_docs():
    return coord.store.docs()


@app.delete("/documents/{name}")
def delete_doc(name: str):
    return {"removed_chunks": coord.store.delete_doc(name)}


@app.post("/search")
def search(req: SearchReq):
    filters = {k: v for k, v in (("doc", req.doc), ("doc_type", req.doc_type)) if v}
    return [{"score": round(h.score, 3), "text": h.chunk.text, **h.ref}
            for h in coord.retriever.retrieve(req.query, k=req.k, filters=filters)]


@app.post("/generate")
def generate(req: GenerateReq):
    try:
        return coord.run(req.query, req.max_stories, req.k, {"doc_type": req.doc_type} if req.doc_type else None,
                         req.max_refine_rounds)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except LLMResponseError as e:
        raise HTTPException(502, str(e))


@app.get("/runs/{run_id}")
def get_run(run_id: RunId):
    try:
        return coord.load_run(run_id)
    except FileNotFoundError:
        raise HTTPException(404, "run not found")


@app.get("/runs/{run_id}/export/{kind}", response_class=PlainTextResponse)
def export_csv(run_id: RunId, kind: str):
    run = get_run(run_id)
    if kind == "stories":
        rows = [{**s.model_dump(), "acceptance_criteria": " | ".join(s.acceptance_criteria), "sources": ",".join(s.sources)} for s in run.stories]
    elif kind == "test_cases":
        rows = [{**c.model_dump(), "steps": " > ".join(c.steps), "covers": ",".join(map(str, c.covers)), "sources": ",".join(c.sources)} for c in run.test_cases]
    else:
        raise HTTPException(400, "kind must be stories|test_cases")
    return to_csv(rows)


@app.post("/push")
def push(req: PushReq):
    run = get_run(req.run_id)
    out = {}
    try:
        # Construct only the connector requested by the caller.
        connector = get_connector(req.target, coord.s)
        if req.target != "testrail":
            out["stories"] = connector.push_stories(run)
        if req.target != "jira":
            out["test_cases"] = connector.push_test_cases(run)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # surface connector errors to the caller
        raise HTTPException(502, f"{type(e).__name__}: {e}")
    return out


@app.post("/feedback")
def feedback(req: FeedbackReq):
    coord.long.remember(req.text, kind="feedback")
    return {"stored": True}
