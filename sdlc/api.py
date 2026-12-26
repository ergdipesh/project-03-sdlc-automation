"""FastAPI backend. Run: uvicorn sdlc.api:app --reload"""
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .agents.coordinator import Coordinator
from .integrations.base import to_csv
from .integrations.factory import get_connector

app = FastAPI(title="AI SDLC Automation", version="1.0")
coord = Coordinator()


class SearchReq(BaseModel):
    query: str
    k: int = 5
    doc: str | None = None
    doc_type: str | None = None


class GenerateReq(BaseModel):
    query: str
    max_stories: int = 8
    k: int = 8
    doc_type: str | None = None
    max_refine_rounds: int = 2


class PushReq(BaseModel):
    run_id: str
    target: str = "mock"  # mock | jira | testrail


class FeedbackReq(BaseModel):
    text: str


@app.get("/health")
def health():
    return {"status": "ok", "llm": coord.s.llm_provider, "embeddings": coord.s.embedding_backend}


@app.post("/documents")
def upload(file: UploadFile = File(...), doc_type: str = Form("BRD")):
    suffix = Path(file.filename).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
    try:
        n = coord.ingest_file(tmp.name, doc_type, name=file.filename)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return {"doc": file.filename, "doc_type": doc_type, "chunks": n}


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


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        return coord.load_run(run_id)
    except FileNotFoundError:
        raise HTTPException(404, "run not found")


@app.get("/runs/{run_id}/export/{kind}", response_class=PlainTextResponse)
def export_csv(run_id: str, kind: str):
    run = coord.load_run(run_id)
    if kind == "stories":
        rows = [{**s.model_dump(), "acceptance_criteria": " | ".join(s.acceptance_criteria), "sources": ",".join(s.sources)} for s in run.stories]
    elif kind == "test_cases":
        rows = [{**c.model_dump(), "steps": " > ".join(c.steps), "covers": ",".join(map(str, c.covers)), "sources": ",".join(c.sources)} for c in run.test_cases]
    else:
        raise HTTPException(400, "kind must be stories|test_cases")
    return to_csv(rows)


@app.post("/push")
def push(req: PushReq):
    run = coord.load_run(req.run_id)
    story_conn = get_connector("jira" if req.target == "jira" else req.target, coord.s)
    case_conn = get_connector("testrail" if req.target in ("jira", "testrail") else req.target, coord.s)
    out = {}
    try:
        if req.target != "testrail":
            out["stories"] = story_conn.push_stories(run)
        if req.target != "jira":
            out["test_cases"] = case_conn.push_test_cases(run)
    except Exception as e:  # surface connector errors to the caller
        raise HTTPException(502, f"{type(e).__name__}: {e}")
    return out


@app.post("/feedback")
def feedback(req: FeedbackReq):
    coord.long.remember(req.text, kind="feedback")
    return {"stored": True}
