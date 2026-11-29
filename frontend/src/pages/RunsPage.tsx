import { useMemo, useState } from "react";
import type { Api } from "../api";
import { href } from "../router";
import type { Application, Dataset, Json, Plugin, Policy, RunSummary, VersionSummary } from "../types";
import { DataTable, DecisionBadge, Link, Loading, Problem, StatusBadge, isJsonObject, message, shortId, useLoad, when } from "../ui";

function parseCases(source: string): Json[] {
  let rows: unknown;
  try {
    rows = JSON.parse(source);
  } catch {
    throw new Error("Enter cases as a valid JSON array.");
  }
  if (!Array.isArray(rows) || rows.length === 0) throw new Error("Add at least one case.");
  const keys = new Set<string>();
  for (const row of rows) {
    if (!isJsonObject(row)
      || typeof row.case_key !== "string"
      || !isJsonObject(row.input)
      || (row.expected != null && !isJsonObject(row.expected))
      || ("metadata" in row && !isJsonObject(row.metadata))
      || Object.keys(row).some((key) => !["case_key", "input", "expected", "metadata"].includes(key))) {
      throw new Error("Each case needs a case_key and an input object. Expected and metadata are optional objects.");
    }
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$/.test(row.case_key)) {
      throw new Error("A case key must start with a letter or digit and use up to 200 letters, digits, dots, underscores or hyphens.");
    }
    if (keys.has(row.case_key)) throw new Error(`Case key '${row.case_key}' is repeated.`);
    keys.add(row.case_key);
  }
  return rows;
}

function CreateTestSet({ api, app }: { api: Api; app: Application }) {
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [draft, setDraft] = useState<VersionSummary | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function create() {
    if (saving) return;
    setSaving(true);
    setProblem(null);
    try {
      if (!name.trim()) throw new Error("Enter a test-set name.");
      const cases = parseCases(source);
      let version = draft;
      if (!version) {
        const dataset = await api.post<Dataset>("/datasets", { name: name.trim(), plugin_id: app.plugin_id });
        version = dataset.versions.find((v) => v.status === "DRAFT") ?? null;
        if (!version) throw new Error("The dataset was created without a draft. Check the dataset list.");
        setDraft(version);
      }
      await api.post(`/versions/${encodeURIComponent(version.id)}/cases`, { cases });
      window.location.hash = href.version(version.id).slice(1);
    } catch (err) {
      setProblem(message(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <details className="panel">
      <summary>Create test set</summary>
      <form className="test-set" onSubmit={(event) => { event.preventDefault(); void create(); }}>
        <p className="small">Create an unreviewed draft for the <strong>{app.plugin_id}</strong> plugin. Saving requires the operator key.</p>
        <label>Test-set name
          <input required maxLength={200} value={name} disabled={saving || draft !== null} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>Cases (JSON)
          <textarea required rows={5} value={source} disabled={saving} aria-describedby="case-format"
                    onChange={(event) => setSource(event.target.value)} />
        </label>
        <p id="case-format" className="muted small">Provide an array. Each case has a unique <code>case_key</code>, an
          <code> input</code> object, and optional <code>expected</code> and <code>metadata</code> objects.</p>
        <button type="submit" disabled={saving}>{saving ? "Saving draft…" : draft ? "Retry adding cases" : "Create draft for review"}</button>
        <Problem text={problem} />
        {draft && problem && <p className="small"><Link to={href.version(draft.id)}>Open the saved draft</Link></p>}
      </form>
    </details>
  );
}

function StartRun({ api }: { api: Api }) {
  const options = useLoad(async () => {
    const [apps, datasets, policies, plugins] = await Promise.all([
      api.get<Application[]>("/applications"),
      api.get<Dataset[]>("/datasets"),
      api.get<Policy[]>("/policies"),
      api.get<Plugin[]>("/plugins"),
    ]);
    return { apps, datasets, policies, plugins };
  }, [api]);
  const [appId, setAppId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [policy, setPolicy] = useState("");
  const [seed, setSeed] = useState("7");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const app = options.data?.apps.find((a) => a.id === appId) ?? options.data?.apps[0];
  const versions = useMemo(
    () =>
      (options.data?.datasets ?? [])
        .filter((d) => d.plugin_id === app?.plugin_id)
        .flatMap((d) => d.versions.filter((v) => v.status === "PUBLISHED").map((v) => ({ ...v, name: d.name }))),
    [options.data, app],
  );
  const version = versions.find((v) => v.id === versionId) ?? versions[0];
  const plugin = options.data?.plugins.find((p) => p.id === app?.plugin_id);
  const metrics = new Set([
    "latency_p50_ms", "latency_p95_ms",
    ...(app?.check_ids ?? plugin?.checks.map((check) => check.id) ?? []),
  ]);
  const policies = (options.data?.policies ?? []).filter(
    (candidate) => candidate.gates.every((gate) => metrics.has(gate.metric)),
  );
  const selectedPolicy = policies.find((p) => p.name === policy) ?? policies[0];

  if (options.loading) return <Loading what="applications, datasets and policies" />;
  if (options.error) return <Problem text={`Cannot offer a new run: ${options.error}`} retry={options.reload} />;
  if (!options.data || !app) return <p className="muted">Register an application to start a run.</p>;
  const { apps } = options.data;

  async function start() {
    if (busy || !app || !version || !selectedPolicy) return;
    setProblem(null);
    setBusy(true);
    try {
      if (app.warmup_url) {
        // Wake a sleeping application from the browser: on Render, requests from the
        // evaluator (inside Render) did not wake a sleeping free service, while a request
        // from outside did. Fire and forget: the evaluator's own warm-up then waits for it
        // to come up. Plain GET, no credentials, opaque response.
        void fetch(app.warmup_url, { mode: "no-cors", cache: "no-store", credentials: "omit" })
          .catch(() => undefined);
      }
      const run = await api.post<RunSummary>("/runs", {
        application_id: app.id, dataset_version_id: version.id, policy: selectedPolicy.name, seed: Number(seed),
      });
      window.location.hash = href.run(run.id).replace(/^#/, "");
    } catch (err) {
      setProblem(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    <form className="panel start-run" onSubmit={(e) => { e.preventDefault(); void start(); }}>
      <h2>Start a run</h2>
      <div className="fields">
        <label>Application
          <select value={app.id} disabled={busy} onChange={(e) => { setAppId(e.target.value); setVersionId(""); setProblem(null); }}>
            {apps.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.plugin_id})</option>)}
          </select>
        </label>
        <label>Published dataset version
          <select value={version?.id ?? ""} disabled={busy || !version} onChange={(e) => setVersionId(e.target.value)}>
            {!version && <option value="">No compatible published version</option>}
            {versions.map((v) => <option key={v.id} value={v.id}>{v.name} v{v.number} · {v.case_count} cases</option>)}
          </select>
        </label>
        <label>Policy
          <select value={selectedPolicy?.name ?? ""} disabled={busy || !selectedPolicy} onChange={(e) => setPolicy(e.target.value)}>
            {!selectedPolicy && <option value="">No compatible policies</option>}
            {policies.map((p) => <option key={p.name} value={p.name}>{p.name} v{p.version}</option>)}
          </select>
        </label>
        <label>Seed
          <input type="number" required min={0} max={2147483647} disabled={busy} value={seed} onChange={(e) => setSeed(e.target.value)} />
        </label>
      </div>
      {!version && <p className="small">Publish a compatible version from <Link to={href.datasets()}>Datasets</Link> or create a test set below.</p>}
      {selectedPolicy?.scope && <p className="small"><strong>Policy scope.</strong> {selectedPolicy.scope}</p>}
      <button type="submit" disabled={busy || !version || !selectedPolicy}>{busy ? "Starting run…" : "Start run"}</button>
      <p className="muted small">The run executes in the background; its report opens and updates when it finishes.
        A sleeping application is woken first, which can add up to a minute. Calls to an LLM-backed bot cost a
        little each time.</p>
      <Problem text={problem} />
    </form>
    <CreateTestSet key={app.plugin_id} api={api} app={app} />
    </>
  );
}

export function RunsPage({ api }: { api: Api }) {
  const runs = useLoad(() => api.get<RunSummary[]>("/runs"), [api]);
  return (
    <section>
      <h1>Runs</h1>
      <p className="lead">Each run evaluates one published dataset version against one application, under one
        release policy. Open a run to see its decision, then any failing case and its cause.</p>
      {runs.loading && <Loading what="runs" />}
      <Problem text={runs.error} retry={runs.reload} />
      {runs.data && runs.data.length === 0 && <p className="muted">No runs yet.</p>}
      {runs.data && runs.data.length > 0 && (
        <DataTable label="Runs">
          <thead>
            <tr><th>Run</th><th>Status</th><th>Decision</th><th>Exit</th><th>Application</th><th>Dataset</th><th>Policy</th><th>Started</th></tr>
          </thead>
          <tbody>
            {runs.data.map((run) => (
              <tr key={run.id}>
                <td><Link to={href.run(run.id)}><code>{shortId(run.id)}</code></Link></td>
                <td><StatusBadge status={run.status} /></td>
                <td><DecisionBadge decision={run.decision} /></td>
                <td>{run.exit_code ?? "—"}</td>
                <td>{run.application.name}</td>
                <td>{run.dataset.name} v{run.dataset.number}</td>
                <td>{run.policy.name} v{run.policy.version}</td>
                <td>{when(run.started_at ?? run.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <StartRun api={api} />
    </section>
  );
}
