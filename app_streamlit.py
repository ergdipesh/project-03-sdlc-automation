"""Streamlit client for the requirements-first SDLC workflow."""
import json
import os

import pandas as pd
import requests
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
st.set_page_config(page_title="AI SDLC Automation", layout="wide")
st.title("AI-Powered SDLC Automation")

try:
    health = requests.get(f"{API}/health", timeout=5)
    health.raise_for_status()
    docs_response = requests.get(f"{API}/documents", timeout=10)
    docs_response.raise_for_status()
    documents = docs_response.json()
    st.caption(f"Backend: {health.json()}")
except requests.RequestException as error:
    st.error(f"Cannot reach API at {API}. Start it with: uvicorn sdlc.api:app. {error}")
    st.stop()


def post(path, payload):
    try:
        response = requests.post(f"{API}{path}", json=payload, timeout=300)
        if not response.ok:
            st.error(response.json().get("detail", response.text))
            return None
        return response.json()
    except (requests.RequestException, ValueError) as error:
        st.error(str(error))
        return None


def processing_controls(prefix, document_default=False):
    choice = st.radio("Processing scope", ["Query", "Complete documents"],
                      index=1 if document_default else 0, key=f"{prefix}_mode", horizontal=True)
    payload = {"mode": "query" if choice == "Query" else "document"}
    selected = st.selectbox("Document", ["All documents"] + list(documents), key=f"{prefix}_doc")
    if selected != "All documents":
        payload["doc"] = selected
    doc_type = st.selectbox("Document type filter", ["All", "BRD", "PRD", "Test", "Other"], key=f"{prefix}_type")
    if doc_type != "All":
        payload["doc_type"] = doc_type
    if choice == "Query":
        payload["query"] = st.text_input("Query", "user registration and login", key=f"{prefix}_query")
        payload["k"] = st.slider("Retrieved chunks", 1, 50, 8, key=f"{prefix}_k")
    else:
        st.caption("Every chunk in the selected documents is processed. Retrieval top-k does not limit extraction.")
    return payload


def render_requirements(report):
    scope = report.get("scope") or {}
    if scope:
        st.caption(f"Scope: {scope['mode']}; processed {scope['chunks_processed']} of "
                   f"{scope['selected_document_chunks']} selected document chunks.")
    for requirement in report.get("requirements", []):
        with st.expander(f"{requirement['id']} [{requirement['category']}]"):
            st.write(requirement["text"])
            for source in requirement["sources"]:
                st.caption(f"{source['doc']} > {source['section']}; page {source['page']}; chunk {source['chunk_id']}")
                st.write("Supporting evidence: " + source["evidence"])
    if report.get("analysis_performed") is False:
        st.caption("Requirement analysis has not been run.")
    findings = report.get("findings", [])
    st.write("Review findings (original requirements are unchanged)")
    if findings:
        st.dataframe(pd.DataFrame([{"kind": f["kind"], "requirement_ids": ", ".join(f["requirement_ids"]),
                                    "description": f["description"], "status": f["status"]} for f in findings]),
                     use_container_width=True)
    else:
        st.caption("No findings reported. This does not establish completeness or consistency.")


t1, t2, tr, t3, t4 = st.tabs(["1. Knowledge base", "2. Search", "3. Requirements", "4. Generate", "5. Export / Push"])
with t1:
    dtype = st.selectbox("Document type", ["BRD", "PRD", "Test", "Other"])
    files = st.file_uploader("Upload BRD / PRD / Test docs", type=["pdf", "docx", "md", "txt"], accept_multiple_files=True)
    if files and st.button("Ingest"):
        for file in files:
            try:
                response = requests.post(f"{API}/documents", files={"file": (file.name, file.getvalue())},
                                         data={"doc_type": dtype}, timeout=120)
                st.write(file.name, response.json())
                if response.ok:
                    documents = requests.get(f"{API}/documents", timeout=10).json()
            except (requests.RequestException, ValueError) as error:
                st.error(str(error))
    st.json(documents)

with t2:
    query = st.text_input("Search your documents")
    if query:
        results = post("/search", {"query": query})
        for hit in results or []:
            with st.expander(f"{hit['doc']} > {hit['section']} (score {hit['score']})"):
                st.write(hit["text"])

with tr:
    options = processing_controls("extract", document_default=True)
    if st.button("Extract requirements", key="extract_requirements"):
        report = post("/requirements/extract", options)
        if report is not None:
            st.session_state["requirements_report"] = report
    report = st.session_state.get("requirements_report")
    if report:
        st.metric("Extracted requirements", len(report["requirements"]))
        if report["requirements"] and st.button("Analyze again", key="analyze_requirements"):
            analysis = post("/requirements/analyze", {"requirements": report["requirements"]})
            if analysis is not None:
                report["findings"] = analysis["findings"]
                report["notes"] = analysis["notes"]
                report["analysis_performed"] = True
        render_requirements(report)
        for note in report.get("notes", []):
            st.info(note)
        st.download_button("Download requirement report", json.dumps(report, ensure_ascii=False, indent=2),
                           "requirements.json", mime="application/json")

with t3:
    options = processing_controls("generate")
    col1, col2 = st.columns(2)
    options["max_stories"] = col1.slider("Max stories", 1, 20, 6)
    options["max_refine_rounds"] = col2.slider("Refinement rounds", 0, 4, 2)
    if st.button("Generate", key="generate_run"):
        run = post("/generate", options)
        if run is not None:
            st.session_state["run"] = run
    run = st.session_state.get("run")
    if run:
        coverage = run["coverage"]
        st.metric("Mapped acceptance-criteria coverage", f"{coverage['percent']}%",
                  f"{coverage['criteria_covered']}/{coverage['criteria_total']}")
        st.caption("Coverage uses structural and lexical checks. Semantic verification has not been performed.")
        requirement_coverage = run.get("requirement_coverage", {})
        if requirement_coverage:
            col1, col2 = st.columns(2)
            col1.metric("Requirements with stories", f"{requirement_coverage['story_percent']}%")
            col2.metric("Requirements with tests", f"{requirement_coverage['test_percent']}%")
            with st.expander("Requirement coverage and traceability"):
                st.json(requirement_coverage)
        for note in run["notes"]:
            st.info(note)
        with st.expander("Original requirements and review findings"):
            render_requirements(run)
        st.subheader("User stories")
        for story in run["stories"]:
            with st.expander(f"{story['id']} - {story['title']} [{story['priority']}]"):
                st.write(f"**As a** {story['as_a']}, **I want** {story['i_want']}, **so that** {story['so_that']}")
                st.caption("Requirements: " + ", ".join(story.get("requirement_ids", [])))
                for i, criterion in enumerate(story["acceptance_criteria"]):
                    ids = story.get("criterion_ids", [])
                    criterion_id = ids[i] if ids else f"Criterion {i + 1}"
                    st.write(f"{criterion_id}: {criterion}")
                    links = story.get("criterion_requirement_ids", [])
                    if links:
                        st.caption("Requirement links: " + ", ".join(links[i]))
                st.caption("Sources: " + "; ".join(
                    f"{run['citations'][cid]['doc']} > {run['citations'][cid]['section']}" for cid in story["sources"]))
        st.subheader("Test cases")
        st.dataframe(pd.DataFrame([{**case, "steps": " > ".join(case["steps"])} for case in run["test_cases"]]),
                     use_container_width=True)
        feedback = st.text_input("Feedback for future runs (stored in long-term memory)")
        if feedback and st.button("Save feedback"):
            if post("/feedback", {"text": feedback}) is not None:
                st.success("Saved")

with t4:
    run = st.session_state.get("run")
    if not run:
        st.write("Generate something first.")
    else:
        for kind in ("stories", "test_cases", "requirements", "findings", "traceability"):
            try:
                response = requests.get(f"{API}/runs/{run['run_id']}/export/{kind}", timeout=30)
                response.raise_for_status()
                st.download_button(f"Download {kind}.csv", response.text, f"{run['run_id']}_{kind}.csv")
            except requests.RequestException as error:
                st.error(str(error))
        target = st.selectbox("Push to", ["mock", "jira", "testrail"])
        if st.button("Push"):
            result = post("/push", {"run_id": run["run_id"], "target": target})
            if result is not None:
                st.json(result)
