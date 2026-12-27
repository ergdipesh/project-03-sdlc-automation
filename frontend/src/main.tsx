import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { ProtectedRoute, authorizedFetch } from "./auth";
import { Delivery, Incidents } from "./delivery";
import { DocumentVersions, Exports, ExtractRequirements, Feedback, Search, SourceInspection } from "./knowledge";
type Artifact = { id: string; [key: string]: unknown };
type RunSummary = { run_id: string; query: string };
type Job = {
  id: string;
  status: string;
  stage: string;
  progress: number;
  error?: string;
  run_id?: string;
};
type Project = {
  id: string;
  name: string;
  settings: { integration_mode: string };
};
type State = {
  run: {
    run_id: string;
    requirements: Artifact[];
    stories: Artifact[];
    test_cases: Artifact[];
    requirement_coverage: { traceability: unknown[] };
    coverage: { percent: number };
    [key: string]: unknown;
  };
  revision: number;
  approvals: Record<string, { action: string }>;
  versions: Record<string, number>;
  history: unknown[];
  publications: Record<string, unknown>[];
  semantic_review: Record<string, unknown>;
  metrics: unknown;
};
const tabs = [
  "Documents",
  "Search",
  "Extract",
  "Requirements",
  "Stories",
  "Tests",
  "Traceability",
  "Approvals",
  "Integrations",
  "History",
  "Exports",
  "Settings",
  "Delivery",
  "Incidents",
] as const;
type Tab = typeof tabs[number];
const artifactKinds = ["requirements", "stories", "test_cases"] as const;
type ArtifactKind = typeof artifactKinds[number];
const artifactTab: Partial<Record<Tab, ArtifactKind>> = {
  Requirements: "requirements",
  Stories: "stories",
  Tests: "test_cases",
};

function artifactStatus(snapshot: State, kind: ArtifactKind, id: string) {
  return snapshot.approvals[kind + ":" + id]?.action || "draft";
}

async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await authorizedFetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const text = await response.text();
    try {
      const value = JSON.parse(text) as { detail?: unknown };
      throw Error(
        typeof value.detail === "string"
          ? value.detail
          : JSON.stringify(value.detail ?? text),
      );
    } catch (e) {
      if (e instanceof Error && e.message !== text) throw e;
      throw Error(text || `Request failed (${response.status})`);
    }
  }
  return response.json();
}
function App({ username, logout }: { username: string; logout: () => void }) {
  const [theme, setTheme] = useState<"dark" | "light">(
    () => (localStorage.getItem("sdlc-theme") === "light" ? "light" : "dark"),
  );
  const [projects, setProjects] = useState<Project[]>([]),
    [project, setProject] = useState(""),
    [name, setName] = useState(""),
    [tab, setTab] = useState<Tab>("Documents");
  const [runs, setRuns] = useState<RunSummary[]>([]),
    [runId, setRunId] = useState(""),
    [state, setState] = useState<State | null>(null);
  const [documents, setDocuments] = useState<Record<string, unknown>>({}),
    [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState(""),
    [actor, setActor] = useState("Reviewer"),
    [comment, setComment] = useState(""),
    [query, setQuery] = useState(""),
    [maxStories, setMax] = useState(8),
    [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<Artifact | null>(null),
    [impact, setImpact] = useState<unknown>(null),
    [mode, setMode] = useState("mock");
  const context = useRef("");
  context.current = project + ":" + runId;
  const settingsDirty = useRef(false);
  const submittedJob = useRef<string | null>(null);
  const [editRevision, setEditRevision] = useState(0);
  const base = "/projects/" + project,
    runBase = base + "/runs/" + runId;
  const kind = artifactTab[tab] ?? "stories";
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("sdlc-theme", theme);
  }, [theme]);
  async function refresh() {
    if (!project) return;
    const selection = project + ":" + runId;
    const [nextDocuments, nextRuns, nextJobs, settings] = await Promise.all([
      api<Record<string, unknown>>(base + "/documents"),
      api<typeof runs>(base + "/runs"),
      api<typeof jobs>(base + "/jobs"),
      api<Project>(base + "/settings"),
    ]);
    if (context.current !== selection) return;
    setDocuments(nextDocuments);
    setRuns(nextRuns);
    setJobs(nextJobs);
    if (!settingsDirty.current) setMode(settings.settings.integration_mode);
    const completed = nextJobs.find(
      (job) => job.id === submittedJob.current && job.status === "completed",
    );
    const id = completed?.run_id || runId || nextRuns.at(-1)?.run_id;
    if (completed) submittedJob.current = null;
    if (!id) return;
    setRunId(id);
    const snapshot = await api<State>(base + "/runs/" + id);
    const changes = await api(base + "/runs/" + id + "/impact");
    if (context.current !== selection) return;
    setState(snapshot);
    setImpact(changes);
  }
  async function action(fn: () => Promise<unknown>) {
    setError("");
    setBusy(true);
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    api<Project[]>("/projects")
      .then(setProjects)
      .catch((e) => setError(String(e)));
  }, []);
  useEffect(() => {
    setState(null);
    setEditing(null);
    const poll = () => void refresh().catch((e) => setError(String(e)));
    poll();
    const timer = setInterval(poll, 2000);
    return () => clearInterval(timer);
  }, [project, runId]);
  async function create() {
    await action(async () => {
      const p = await api<Project>("/projects", "POST", { name });
      setProjects(await api<Project[]>("/projects"));
      setRunId("");
      setProject(p.id);
    });
  }
  async function decide(kind: ArtifactKind, artifact: Artifact, decision: "approved" | "rejected") {
    await action(() =>
      api(runBase + "/decisions", "POST", {
        kind,
        artifact_id: artifact.id,
        decision,
        revision: state!.revision,
        actor,
        comment,
      }),
    );
  }
  async function upload(form: HTMLFormElement) {
    const options = new FormData(form);
    const files = options.getAll("files").filter((item): item is File => item instanceof File && !!item.name);
    await action(async () => {
      const failed = [];
      for (const file of files) {
        const body = new FormData();
        body.set("file", file);
        body.set("doc_type", String(options.get("doc_type")));
        const ocr = options.get("ocr");
        if (ocr) body.set("ocr", String(ocr));
        const response = await authorizedFetch(base + "/documents", { method: "POST", body });
        if (response.status === 401) throw Error("Session expired.");
        if (!response.ok) failed.push(`${file.name}: ${await response.text()}`);
      }
      if (failed.length) throw Error(failed.join("\n"));
    });
    const input = form.elements.namedItem("files");
    if (input instanceof HTMLInputElement) input.value = "";
  }
  function artifacts(kind: ArtifactKind) {
    return state?.run[kind] ?? [];
  }
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          SDLC<span>Requirements to reviewed delivery</span>
        </div>
        <label>
          Project
          <select
            value={project}
            onChange={(e) => {
              settingsDirty.current = false;
              submittedJob.current = null;
              setRunId("");
              setProject(e.target.value);
            }}
          >
            <option value="">Select project</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <div className="create">
          <input
            aria-label="New project name"
            placeholder="New project name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <button disabled={!name.trim() || busy} onClick={() => void create()}>
            Create
          </button>
        </div>
        <nav>
          {tabs.map((t) => (
            <button
              className={tab === t ? "active" : ""}
              onClick={() => {
                setEditing(null);
                setTab(t);
              }}
              key={t}
            >
              {t}
            </button>
          ))}
        </nav>
        <small>Local JSON storage<br />Offline mock available</small>
      </aside>
      <main>
        <header>
          <div>
            <p className="eyebrow">AI WORKBENCH</p>
            <h1>{tab}</h1>
          </div>
          <label>
            Workflow snapshot
            <select value={runId} onChange={(e) => setRunId(e.target.value)}>
              <option value="">Select run</option>
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.query} · {r.run_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <div className="account-actions">
            <button
              className="theme-toggle"
              type="button"
              aria-label="Toggle color theme"
              aria-pressed={theme === "light"}
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? "Light theme" : "Dark theme"}
            </button>
            <span className="account-name" title={username}>{username}</span>
            <button type="button" className="sign-out" onClick={logout}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="2" strokeLinecap="round"
                strokeLinejoin="round" aria-hidden="true">
                <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M10 12h11m-5-5 5 5-5 5" />
              </svg>
              Sign out
            </button>
          </div>
        </header>
        {error && (
          <div role="alert" className="error">
            {error}
          </div>
        )}
        {!project ? (
          <section>
            <h2>Start with a project</h2>
            <p>
              Create an isolated workspace, upload your requirements and
              generate a reviewable workflow.
            </p>
          </section>
        ) : (
          <>
            <section className="toolbar">
              <input
                aria-label="Generation query"
                placeholder="Optional query; empty processes complete documents"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <label>
                Story limit
                <input
                  type="number"
                  min="1"
                  max="20"
                  value={maxStories}
                  onChange={(e) => setMax(Number(e.target.value))}
                />
              </label>
              <button
                disabled={busy}
                onClick={() =>
                  void action(() =>
                    api<{ id: string }>(base + "/jobs", "POST", {
                      mode: query ? "query" : "document",
                      ...(query ? { query } : {}),
                      max_stories: maxStories,
                      max_refine_rounds: 2,
                    }).then((job) => {
                      submittedJob.current = job.id;
                    }),
                  )
                }
              >
                Generate workflow
              </button>
            </section>
            {jobs
              .filter((j) =>
                ["queued", "running", "failed", "interrupted"].includes(
                  j.status,
                ),
              )
              .map((j) => (
                <section key={j.id}>
                  <strong>
                    {j.status}: {j.stage}
                  </strong>
                  <progress value={j.progress} max="100" />
                  {j.error && <p>{j.error}</p>}
                </section>
              ))}
            {tab === "Documents" && (
              <section>
                <h2>Project knowledge base</h2>
                <p>
                  PDF, DOCX, Markdown, TXT and Excel. Uploading the same name
                  creates a new source version.
                </p>
                <form className="knowledge-grid" onSubmit={(event) => {
                  event.preventDefault();
                  void upload(event.currentTarget);
                }}>
                  <label>Documents<input name="files" type="file" multiple required
                    accept=".pdf,.docx,.md,.txt,.xlsx,.xlsm" /></label>
                  <label>Document type<select name="doc_type">
                    <option>BRD</option><option>PRD</option><option>Test</option><option>Other</option>
                  </select></label>
                  <label>OCR for scanned PDFs<select name="ocr">
                    <option value="">Server default</option><option value="true">Enabled</option>
                    <option value="false">Disabled</option>
                  </select></label>
                  <button disabled={busy}>Upload documents</button>
                </form>
                {Object.entries(documents).map(([name, details]) => (
                  <article key={name}>
                    <h3>{name}</h3>
                    <pre>{JSON.stringify(details, null, 2)}</pre>
                    <DocumentVersions key={base + name} api={api} base={base} name={name} />
                    <button
                      onClick={() =>
                        void action(() =>
                          api(
                            base + "/documents/" + encodeURIComponent(name),
                            "DELETE",
                          ),
                        )
                      }
                    >
                      Delete source and versions
                    </button>
                  </article>
                ))}
              </section>
            )}
            {tab === "Search" && <Search key={base} api={api} base={base} names={Object.keys(documents)} />}
            {tab === "Extract" && <ExtractRequirements key={base} api={api} base={base} names={Object.keys(documents)} />}
            {!state && (artifactTab[tab] || ["Traceability", "Approvals", "Integrations", "History", "Exports"].includes(tab)) && (
              <section>
                Generate a workflow to review requirements, stories and tests.
              </section>
            )}
            {state && artifactTab[tab] && (
              <>
                <div className="stats">
                  <span>Snapshot revision {state.revision}</span>
                  <span>
                    Mapped criterion coverage {state.run.coverage.percent}%
                  </span>
                  <span>{artifacts(kind).length} artifacts</span>
                </div>
                {artifacts(kind).map((a) => {
                  const status = artifactStatus(state, kind, a.id);
                  return (
                    <article key={a.id}>
                      <div className="row">
                        <h3>{String(a.title || a.text)}</h3>
                        <span className={`badge status-${status}`}>
                          {status}
                        </span>
                      </div>
                      <small>
                        {a.id} ? version {state.versions[kind + ":" + a.id]}
                      </small>
                      {a.i_want !== undefined && (
                        <p>
                          As a {String(a.as_a)}, I want {String(a.i_want)}, so
                          that {String(a.so_that)}.
                        </p>
                      )}
                      {["acceptance_criteria", "steps"].map(
                        (field) =>
                          Array.isArray(a[field]) && (
                            <ol key={field}>
                              {(a[field] as string[]).map((text, i) => (
                                <li key={i}>{text}</li>
                              ))}
                            </ol>
                          ),
                      )}
                      {a.expected !== undefined && (
                        <p>Expected: {String(a.expected)}</p>
                      )}
                      <details>
                        <summary>Traceability and supporting evidence</summary>
                        <pre>
                          {JSON.stringify(
                            {
                              sources: a.sources,
                              requirements: a.requirement_ids,
                              criteria: a.criterion_ids,
                            },
                            null,
                            2,
                          )}
                        </pre>
                        {Array.isArray(a.sources) && a.sources.map((source, index) => {
                          const chunkId = typeof source === "string" ? source : source?.chunk_id;
                          return typeof chunkId === "string" &&
                            <SourceInspection key={base + chunkId + ":" + index}
                              api={api} base={base} chunkId={chunkId} />;
                        })}
                      </details>
                      <div className="actions">
                        <button
                          onClick={() => {
                            setEditRevision(state.revision);
                            setEditing({ ...a });
                          }}
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => void decide(kind, a, "approved")}
                        >
                          Approve
                        </button>
                        <button
                          onClick={() => void decide(kind, a, "rejected")}
                        >
                          Reject
                        </button>
                        <button
                          onClick={() =>
                            void action(() =>
                              api(runBase + "/regenerate", "POST", {
                                requirement_ids:
                                  kind === "requirements" ? [a.id] : [],
                                story_ids: kind === "stories" ? [a.id] : [],
                                test_case_ids:
                                  kind === "test_cases" ? [a.id] : [],
                                actor,
                              }),
                            )
                          }
                        >
                          Regenerate selected artifact
                        </button>
                      </div>
                    </article>
                  );
                })}
              </>
            )}
            {editing && (
              <section className="editor">
                <h2>Edit artifact</h2>
                <p>
                  Saving clears approvals and semantic review. Changing criteria
                  removes stale tests; regenerate them after editing.
                </p>
                {Object.entries(editing)
                  .filter(
                    ([key, value]) =>
                      [
                        "text",
                        "title",
                        "as_a",
                        "i_want",
                        "so_that",
                        "preconditions",
                        "expected",
                        "acceptance_criteria",
                        "steps",
                      ].includes(key) &&
                      (typeof value === "string" || Array.isArray(value)),
                  )
                  .map(([key, value]) => (
                    <label key={key}>
                      {key.replaceAll("_", " ")}
                      <textarea
                        value={
                          Array.isArray(value)
                            ? value.join("\n")
                            : String(value)
                        }
                        onChange={(e) =>
                          setEditing({
                            ...editing,
                            [key]: Array.isArray(value)
                              ? e.target.value.split("\n").filter(Boolean)
                              : e.target.value,
                          })
                        }
                      />
                    </label>
                  ))}
                <button
                  disabled={busy}
                  onClick={() =>
                    void action(async () => {
                      await api(
                        runBase + "/artifacts/" + kind + "/" + editing.id,
                        "PUT",
                        {
                          payload: editing,
                          revision: editRevision,
                          actor,
                          comment,
                        },
                      );
                      setEditing(null);
                    })
                  }
                >
                  Save draft
                </button>
                <button onClick={() => setEditing(null)}>Cancel</button>
              </section>
            )}
            {state && tab === "Traceability" && (
              <>
                <section>
                  <h2>Requirement coverage and gaps</h2>
                  <pre>
                    {JSON.stringify(state.run.requirement_coverage, null, 2)}
                  </pre>
                </section>
                <section>
                  <h2>Semantic quality review</h2>
                  <p>
                    Mock mode marks semantic entailment as unverified. Real
                    model judgments still require human review.
                  </p>
                  <button
                    onClick={() =>
                      void action(() => api(runBase + "/review", "POST"))
                    }
                  >
                    Review current snapshot
                  </button>
                  <pre>{JSON.stringify(state.semantic_review, null, 2)}</pre>
                </section>
                <section>
                  <h2>Source change impact</h2>
                  <pre>{JSON.stringify(impact, null, 2)}</pre>
                </section>
              </>
            )}
            {state && tab === "Approvals" && (
              <section>
                <h2>Review queue</h2>
                <label>
                  Reviewer
                  <input
                    value={actor}
                    onChange={(e) => setActor(e.target.value)}
                  />
                </label>
                <label>
                  Review note
                  <textarea
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                  />
                </label>
                {artifactKinds.flatMap((k) =>
                  artifacts(k).map((a) => {
                    const status = artifactStatus(state, k, a.id);
                    return (
                      <article key={k + a.id}>
                        <strong>
                          {k}: {String(a.title || a.text)}
                        </strong>
                        <p className={`status-text status-${status}`}>
                          {status}
                        </p>
                        <button onClick={() => void decide(k, a, "approved")}>
                          Approve current version
                        </button>
                        <button onClick={() => void decide(k, a, "rejected")}>
                          Reject
                        </button>
                      </article>
                    );
                  }),
                )}
              </section>
            )}
            {state && tab === "Integrations" && (
              <section>
                <h2>Publish approved artifacts</h2>
                <p>
                  Mode: {mode}. Upstream requirements and stories must also be
                  approved. Credentials remain on the backend.
                </p>
                {["jira", "testrail"].map((target) => (
                  <button
                    key={target}
                    disabled={busy}
                    onClick={() =>
                      void action(() =>
                        api(runBase + "/publish", "POST", { target }),
                      )
                    }
                  >
                    Publish to {target}
                  </button>
                ))}
                {state.publications.map((p, i) => (
                  <article key={i}>
                    <pre>{JSON.stringify(p, null, 2)}</pre>
                    {p.status !== "published" && p.status !== "failed" && (
                      <button
                        onClick={() => {
                          const external_id = window.prompt(
                            "Verified remote ID, or ABSENT after checking the remote system",
                          );
                          if (external_id)
                            void action(() =>
                              api(runBase + "/publications/reconcile", "POST", {
                                key: p.key,
                                actor,
                                ...(external_id === "ABSENT"
                                  ? { confirmed_absent: true }
                                  : { external_id }),
                              }),
                            );
                        }}
                      >
                        Reconcile outcome
                      </button>
                    )}
                  </article>
                ))}
              </section>
            )}
            {state && tab === "History" && (
              <section>
                <h2>Workflow metrics</h2>
                <pre>{JSON.stringify(state.metrics, null, 2)}</pre>
                <h2>Approval and artifact history</h2>
                {state.history.map((event, i) => (
                  <details key={i}>
                    <summary>
                      Event {i + 1}:{" "}
                      {String((event as Record<string, unknown>).action)}
                    </summary>
                    <pre>{JSON.stringify(event, null, 2)}</pre>
                  </details>
                ))}
              </section>
            )}
            {state && state.run.run_id === runId && tab === "Exports" &&
              <Exports key={runBase} path={runBase} runId={state.run.run_id} run={state.run} />}
            {tab === "Delivery" && (runId
              ? <Delivery key={runBase} api={api} path={runBase + "/delivery"} />
              : <section>Select a workflow snapshot to generate a delivery bundle.</section>)}
            {tab === "Incidents" && <Incidents key={base} api={api} path={base + "/incidents"} />}
            {tab === "Settings" && <Feedback key={base} api={api} base={base} />}
            {tab === "Settings" && (
              <section>
                <h2>Project settings</h2>
                <label>
                  Integration mode
                  <select
                    value={mode}
                    onChange={(e) => {
                      settingsDirty.current = true;
                      setMode(e.target.value);
                    }}
                  >
                    <option value="mock">Mock ? local records</option>
                    <option value="real">
                      Real ? configured REST services
                    </option>
                  </select>
                </label>
                <button
                  onClick={() =>
                    void action(async () => {
                      await api(base + "/settings", "PUT", {
                        integration_mode: mode,
                      });
                      settingsDirty.current = false;
                    })
                  }
                >
                  Save settings
                </button>
                <p>
                  Signed in as <strong>{username}</strong>. Everyone in this
                  classroom shares the workspace. Reviewer names are audit labels.
                </p>
                <p>
                  Set the LLM provider and credentials in .env. Configure models,
                  embeddings, OCR and integration destinations in sdlc/config.py.
                </p>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ProtectedRoute>{(session) => <App {...session} />}</ProtectedRoute>
  </React.StrictMode>,
);
