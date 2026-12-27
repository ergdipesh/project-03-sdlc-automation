import csv
import io

import pytest

from sdlc.validation import GenerateRequest
from sdlc.workbench_api import service


def test_project_knowledge_workflow(client):
    project = client.post("/projects", json={"name": "Knowledge classroom"}).json()["id"]
    other = client.post("/projects", json={"name": "Separate project"}).json()["id"]
    base = f"/projects/{project}"
    name = "Intake notes.md"
    old = b"# Intake\n\nFR-1: The portal must accept a password reset request."
    assert client.post(f"{base}/documents", files={"file": (name, old)}, data={"doc_type": "PRD"}).is_success

    for mode in ("vector", "keyword", "hybrid"):
        response = client.post(f"{base}/search", json={
            "query": "password reset", "mode": mode, "k": 1, "doc": name,
            "doc_type": "PRD", "section": "Intake", "version": 1, "requirement_ref": "FR-1",
            "min_score": 0, "rerank": False, "include_neighbors": True, "token_budget": 1024,
        })
        assert response.is_success, response.text
        hit, = response.json()
        assert "password reset" in hit["text"] and hit["version"] == 1
        assert hit["scores"]["relevance"] > 0
        assert hit["is_neighbor"] is False
    chunk_id = hit["chunk_id"]

    extract = client.post(f"{base}/requirements/extract", json={
        "mode": "document", "doc": name, "analyze": False,
    })
    assert extract.is_success, extract.text
    report = extract.json()
    assert not report["analysis_performed"] and len(report["requirements"]) == 1
    analysis = client.post(f"{base}/requirements/analyze", json={"requirements": report["requirements"]})
    assert analysis.is_success, analysis.text
    assert analysis.json()["requirements"] == report["requirements"]
    assert "findings" in analysis.json()
    assert client.get(f"/projects/{other}/sources/{chunk_id}").status_code == 404

    replacement = old.replace(b"accept", b"validate")
    assert client.post(f"{base}/documents", files={"file": (name, replacement)}).is_success
    versions = client.get(f"{base}/documents/Intake%20notes.md/versions").json()
    assert [(row["version"], row["active"]) for row in versions] == [(1, False), (2, True)]
    citation = client.get(f"{base}/sources/{chunk_id}").json()
    assert citation["metadata"]["version"] == 1
    assert "accept a password" in citation["text"]

    evaluation = client.post("/retrieval/evaluate", json={"mode": "all", "k": 2})
    assert evaluation.is_success
    assert set(evaluation.json()["results"]) == {"hybrid", "vector", "keyword"}
    for result in evaluation.json()["results"].values():
        assert result["k"] == 2
        assert result["metrics"].keys() == {"precision_at_k", "recall_at_k", "mrr"}

    feedback = "Use audit-friendly titles"
    assert client.post(f"{base}/feedback", json={"text": feedback}).json() == {"stored": True}
    assert any(note["text"] == feedback for note in service().coordinator(project).long.notes)
    assert not service().coordinator(other).long.notes


def test_project_exports_use_the_current_reviewed_snapshot(client):
    project = client.post("/projects", json={"name": "Export classroom"}).json()["id"]
    other = client.post("/projects", json={"name": "Separate project"}).json()["id"]
    bench = service()
    bench.coordinator(project).ingest_file("sample_docs/sample_brd.md")
    snapshot = bench.generate(project, GenerateRequest(mode="document", max_stories=1))
    run = snapshot["run"]["run_id"]
    story = snapshot["run"]["stories"][0]["id"]
    path = f"/projects/{project}/runs/{run}"
    edit = client.put(f"{path}/artifacts/stories/{story}", json={
        "payload": {"title": "Human-reviewed title"}, "revision": snapshot["revision"], "actor": "Teacher",
    })
    assert edit.is_success, edit.text
    for kind in ("stories", "test_cases", "requirements", "findings", "traceability"):
        response = client.get(f"{path}/export/{kind}")
        assert response.is_success and response.headers["content-type"].startswith("text/plain")
        if kind == "stories":
            assert next(csv.DictReader(io.StringIO(response.text)))["title"] == "Human-reviewed title"
    assert client.get(f"{path}/export/unknown").status_code == 400
    assert client.get(f"/projects/{other}/runs/{run}/export/stories").status_code == 404


@pytest.mark.parametrize("override", [None, "true", "false"])
def test_project_upload_forwards_ocr_setting(client, monkeypatch, override):
    from sdlc.ingestion import parsers

    original = parsers.parse_document
    settings_seen = []

    def fake_pdf(path, settings):
        assert path.suffix == ".pdf"
        settings_seen.append(settings.ocr_enabled)
        return original("sample_docs/sample_brd.md", settings)

    monkeypatch.setattr(parsers, "parse_document", fake_pdf)
    project = client.post("/projects", json={"name": "OCR classroom"}).json()["id"]
    coordinator = service().coordinator(project)
    monkeypatch.setattr(coordinator.s, "ocr_enabled", True)
    data = {"doc_type": "PRD"}
    if override is not None:
        data["ocr"] = override
    response = client.post(f"/projects/{project}/documents", files={"file": ("scan.pdf", b"PDF fixture")}, data=data)
    assert response.is_success, response.text
    assert settings_seen == [override != "false"]
    assert coordinator.s.ocr_enabled is True
