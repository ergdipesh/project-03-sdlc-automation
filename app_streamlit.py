"""Streamlit UI. Run: streamlit run app_streamlit.py   (talks to the FastAPI backend)"""
import os

import pandas as pd
import requests
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
st.set_page_config(page_title="AI SDLC Automation", layout="wide")
st.title("AI-Powered SDLC Automation")

try:
    st.caption(f"Backend: {requests.get(f'{API}/health', timeout=5).json()}")
except Exception:
    st.error(f"Cannot reach API at {API}. Start it with: uvicorn sdlc.api:app")
    st.stop()

t1, t2, t3, t4 = st.tabs(["1 · Knowledge base", "2 · Search", "3 · Generate", "4 · Export / Push"])

with t1:
    dtype = st.selectbox("Document type", ["BRD", "PRD", "Test", "Other"])
    files = st.file_uploader("Upload BRD / PRD / Test docs", type=["pdf", "docx", "md", "txt"], accept_multiple_files=True)
    if files and st.button("Ingest"):
        for f in files:
            r = requests.post(f"{API}/documents", files={"file": (f.name, f.getvalue())}, data={"doc_type": dtype})
            st.write(f.name, r.json())
    st.json(requests.get(f"{API}/documents").json())

with t2:
    q = st.text_input("Semantic search over your documents")
    if q:
        for h in requests.post(f"{API}/search", json={"query": q}).json():
            with st.expander(f"{h['doc']} › {h['section']} (score {h['score']})"):
                st.write(h["text"])

with t3:
    query = st.text_input("What should I generate stories & tests for?", "user registration and login")
    c1, c2 = st.columns(2)
    n = c1.slider("Max stories", 1, 20, 6)
    rounds = c2.slider("Refinement rounds", 0, 4, 2)
    if st.button("Generate"):
        r = requests.post(f"{API}/generate", json={"query": query, "max_stories": n, "max_refine_rounds": rounds})
        if r.ok:
            st.session_state["run"] = r.json()
        else:
            st.error(r.json().get("detail", r.text))
    run = st.session_state.get("run")
    if run:
        cov = run["coverage"]
        st.metric("Mapped acceptance-criteria coverage", f"{cov['percent']}%", f"{cov['criteria_covered']}/{cov['criteria_total']}")
        st.caption("Mapping includes structural and lexical checks. Semantic verification has not been performed.")
        for note in run["notes"]:
            st.info(note)
        st.subheader("User stories")
        for s in run["stories"]:
            with st.expander(f"{s['id']} · {s['title']} [{s['priority']}]"):
                st.write(f"**As a** {s['as_a']}, **I want** {s['i_want']}, **so that** {s['so_that']}")
                st.write("**Acceptance criteria**")
                for c in s["acceptance_criteria"]:
                    st.write("- " + c)
                st.caption("Sources: " + "; ".join(
                    f"{run['citations'][c]['doc']} › {run['citations'][c]['section']}" for c in s["sources"]))
        st.subheader("Test cases")
        st.dataframe(pd.DataFrame([{**c, "steps": " > ".join(c["steps"])} for c in run["test_cases"]]), use_container_width=True)
        fb = st.text_input("Feedback for future runs (stored in long-term memory)")
        if fb and st.button("Save feedback"):
            requests.post(f"{API}/feedback", json={"text": fb})
            st.success("Saved")

with t4:
    run = st.session_state.get("run")
    if not run:
        st.write("Generate something first.")
    else:
        for kind in ("stories", "test_cases"):
            st.download_button(f"Download {kind}.csv", requests.get(f"{API}/runs/{run['run_id']}/export/{kind}").text,
                               f"{run['run_id']}_{kind}.csv")
        target = st.selectbox("Push to", ["mock", "jira", "testrail"])
        if st.button("Push"):
            st.json(requests.post(f"{API}/push", json={"run_id": run["run_id"], "target": target}).json())
