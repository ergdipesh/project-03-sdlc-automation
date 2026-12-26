"""Exercise the actual Streamlit script against the offline FastAPI test client."""
from pathlib import Path
from urllib.parse import urlsplit

from streamlit.testing.v1 import AppTest


def test_streamlit_requirements_analysis_and_document_generation(client, coord, monkeypatch):
    coord.ingest_file("sample_docs/requirements_review.md", "PRD")

    class Response:
        def __init__(self, response):
            self.response, self.ok, self.text = response, response.is_success, response.text
        def json(self):
            return self.response.json()
        def raise_for_status(self):
            self.response.raise_for_status()

    monkeypatch.setattr("requests.get", lambda url, **kwargs: Response(client.get(urlsplit(url).path)))
    monkeypatch.setattr("requests.post", lambda url, **kwargs: Response(client.post(urlsplit(url).path, json=kwargs.get("json"))))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app_streamlit.py"), default_timeout=30).run()
    assert not app.exception
    app.selectbox(key="extract_doc").select("requirements_review.md").run()
    app.button(key="extract_requirements").click().run()
    assert not app.exception
    report = app.session_state["requirements_report"]
    assert len(report["requirements"]) == 13 and report["findings"]
    original = report["requirements"]
    app.button(key="analyze_requirements").click().run()
    assert not app.exception and app.session_state["requirements_report"]["requirements"] == original
    app.radio(key="generate_mode").set_value("Complete documents").run()
    app.selectbox(key="generate_doc").select("requirements_review.md").run()
    app.button(key="generate_run").click().run()
    assert not app.exception
    run = app.session_state["run"]
    assert run["scope"]["mode"] == "document" and len(run["requirements"]) == 13
    assert run["requirement_coverage"]["requirements_without_stories"]
    assert any(metric.label == "Requirements with tests" for metric in app.metric)
