import React, { useEffect, useState } from "react";

type Api = <T>(path: string, method?: string, body?: unknown) => Promise<T>;
type Bundle = {
  id: string;
  design: { architecture: string };
  requirements: string[];
  review_mode: string;
  review: { findings: string[] };
  files: Record<string, string>;
  test: { passed: boolean; output: string } | null;
  pull_request: { url: string; number: number } | null;
};
type Incident = {
  id: string;
  title: string;
  status: string;
  severity: string;
  history: { actor: string; status: string; note: string; at: number }[];
};

function usePanel<T>(api: Api, path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    let active = true;
    api<T>(path).then((value) => active && setData(value))
      .catch((e) => active && setError(e.message)).finally(() => active && setBusy(false));
    return () => { active = false; };
  }, [api, path]);

  async function submit(url: string, method: string, body?: unknown) {
    setBusy(true);
    setError("");
    try {
      setData(await api<T>(url, method, body));
      return true;
    } catch (e) {
      setError(String(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { data, busy, error, submit };
}

export function Delivery({ api, path }: { api: Api; path: string }) {
  const { data: bundle, busy, error, submit } = usePanel<Bundle>(api, path);
  return <section aria-busy={busy}>
    <h2>Python intake prototype</h2>
    <p>Approve the selected run’s requirements before generating. Review the design and code before opening a draft PR.</p>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="actions">
      <button disabled={busy} onClick={() => void submit(path, "POST")}>Generate bundle</button>
      <button disabled={busy || !bundle} onClick={() => bundle &&
        void submit(path + "/tests", "POST", { bundle_id: bundle.id })}>Run tests</button>
      <button disabled={busy || !bundle?.test?.passed || !!bundle.pull_request} onClick={() => bundle &&
        window.confirm("Send the tested prototype to the configured GitHub repository and open a draft PR?") &&
        void submit(path + "/pull-request", "POST", { bundle_id: bundle.id })}>Open GitHub draft PR</button>
    </div>
    {bundle && <>
      <h3>Architecture</h3>
      <p>{bundle.design.architecture}</p>
      <p>Source requirements: {bundle.requirements.join(", ")}</p>
      <h3>Code review ({bundle.review_mode})</h3>
      {bundle.review.findings.length ? <ul>{bundle.review.findings.map((finding, index) =>
        <li key={index}>{finding}</li>)}</ul> : <p>No findings returned.</p>}
      {Object.entries(bundle.files).map(([name, code]) =>
        <details key={name}><summary>{name}</summary><pre>{code}</pre></details>)}
      {bundle.test && <details open><summary>{bundle.test.passed ? "Tests passed" : "Tests failed"}</summary>
        <pre>{bundle.test.output}</pre></details>}
      {bundle.pull_request && <p><a href={bundle.pull_request.url} target="_blank" rel="noreferrer">
        View draft PR #{bundle.pull_request.number}</a></p>}
    </>}
  </section>;
}

const stages = ["open", "investigating", "mitigated", "resolved"];

export function Incidents({ api, path }: { api: Api; path: string }) {
  const { data, busy, error, submit } = usePanel<Incident[]>(api, path);
  return <section aria-busy={busy}>
    <h2>Incident log</h2>
    {error && <p role="alert" className="error">{error}</p>}
    <form onSubmit={async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const fields = new FormData(form);
      if (await submit(path, "POST", {
        title: fields.get("title"), severity: fields.get("severity"), details: fields.get("details"),
      })) form.reset();
    }}>
      <label>Title<input name="title" required maxLength={200} /></label>
      <label>Severity<select name="severity" defaultValue="SEV3">
        <option>SEV1</option><option>SEV2</option><option>SEV3</option>
      </select></label>
      <label>Incident details<textarea name="details" required maxLength={4000} /></label>
      <button disabled={busy}>Log incident</button>
    </form>
    {data?.map((item) => <article key={item.id}>
      <h3>{item.title}</h3>
      <p>{item.severity} · {item.status}</p>
      <ol>{item.history.map((entry, index) => <li key={index}>
        {new Date(entry.at * 1000).toLocaleString()} · {entry.actor} · {entry.status}
        <p>{entry.note}</p>
      </li>)}</ol>
      {item.status !== "resolved" && <form key={item.status} onSubmit={async (event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        await submit(path + "/" + item.id, "PATCH", { status: fields.get("status"), note: fields.get("note") });
      }}>
        <label>New status<select name="status">
          {stages.slice(stages.indexOf(item.status) + 1).map((stage) => <option key={stage}>{stage}</option>)}
        </select></label>
        <label>Update note<textarea name="note" required maxLength={4000} /></label>
        <button disabled={busy}>Update incident</button>
      </form>}
    </article>)}
  </section>;
}
