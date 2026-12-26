import tempfile

import pytest
from fastapi.testclient import TestClient

from sdlc.agents.coordinator import Coordinator
from sdlc.config import Settings


@pytest.fixture
def coord(tmp_path):
    c = Coordinator(Settings(data_dir=tmp_path, llm_provider="mock", embedding_backend="hashing"))
    c.ingest_file("sample_docs/sample_brd.md", "BRD")
    return c


@pytest.fixture
def anonymous(coord, monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("EMBEDDING_BACKEND", "hashing")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("DEMO_USERNAME", "teacher")
    monkeypatch.setenv("DEMO_PASSWORD", "lesson-secret")
    monkeypatch.setenv("JWT_MINUTES", "60")
    from sdlc import api
    monkeypatch.setattr(api, "coord", coord)
    with TestClient(api.app) as c:
        yield c


@pytest.fixture
def client(anonymous):
    login = anonymous.post("/auth/login", json={"username": "teacher", "password": "lesson-secret"})
    assert login.status_code == 200
    anonymous.headers["Authorization"] = "Bearer " + login.json()["access_token"]
    return anonymous

