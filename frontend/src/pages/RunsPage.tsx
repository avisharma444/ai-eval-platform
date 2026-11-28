import { useMemo, useState } from "react";
import type { Api } from "../api";
import { href } from "../router";
import type { Application, Dataset, Policy, RunSummary } from "../types";
import { DecisionBadge, Link, Loading, Problem, StatusBadge, message, shortId, useLoad, when } from "../ui";

function StartRun({ api }: { api: Api }) {
  const options = useLoad(async () => {
    const [apps, datasets, policies] = await Promise.all([
      api.get<Application[]>("/applications"),
      api.get<Dataset[]>("/datasets"),
      api.get<Policy[]>("/policies"),
    ]);
    return { apps, datasets, policies };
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
        .filter((d) => !app || d.plugin_id === app.plugin_id)
        .flatMap((d) => d.versions.filter((v) => v.status === "PUBLISHED").map((v) => ({ ...v, name: d.name }))),
    [options.data, app],
  );
  const version = versions.find((v) => v.id === versionId) ?? versions[0];
  const chosenPolicy = policy || options.data?.policies[0]?.name || "";

  if (options.loading) return <Loading what="applications, datasets and policies" />;
  if (options.error) return <Problem text={`Cannot offer a new run: ${options.error}`} />;
  if (!options.data!.apps.length || !versions.length)
    return <p className="muted">A run needs a registered application and a published dataset version.</p>;

  async function start() {
    setProblem(null);
    setBusy(true);
    try {
      if (app!.warmup_url) {
        // Wake a sleeping application from the browser: on Render, requests from the
        // evaluator (inside Render) did not wake a sleeping free service, while a request
        // from outside did. Fire and forget: the evaluator's own warm-up then waits for it
        // to come up. Plain GET, no credentials, opaque response.
        void fetch(app!.warmup_url, { mode: "no-cors", cache: "no-store", credentials: "omit" })
          .catch(() => undefined);
      }
      const run = await api.post<RunSummary>("/runs", {
        application_id: app!.id, dataset_version_id: version!.id, policy: chosenPolicy, seed: Number(seed),
      });
      window.location.hash = href.run(run.id).replace(/^#/, "");
    } catch (err) {
      setProblem(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel start-run" onSubmit={(e) => { e.preventDefault(); void start(); }}>
      <h2>Start a run</h2>
      <div className="fields">
        <label>Application
          <select value={app?.id} onChange={(e) => setAppId(e.target.value)}>
            {options.data!.apps.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.plugin_id})</option>)}
          </select>
        </label>
        <label>Published dataset version
          <select value={version?.id} onChange={(e) => setVersionId(e.target.value)}>
            {versions.map((v) => <option key={v.id} value={v.id}>{v.name} v{v.number} · {v.case_count} cases</option>)}
          </select>
        </label>
        <label>Policy
          <select value={chosenPolicy} onChange={(e) => setPolicy(e.target.value)}>
            {options.data!.policies.map((p) => <option key={p.name} value={p.name}>{p.name} v{p.version}</option>)}
          </select>
        </label>
        <label>Seed
          <input type="number" min={0} value={seed} onChange={(e) => setSeed(e.target.value)} />
        </label>
      </div>
      <button type="submit" disabled={busy}>Start run</button>
      <p className="muted small">The run executes in the background; its report opens and updates when it finishes.
        A sleeping application is woken first, which can add up to a minute. Calls to an LLM-backed bot cost a
        little each time.</p>
      <Problem text={problem} />
    </form>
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
      <Problem text={runs.error} />
      {runs.data && runs.data.length === 0 && <p className="muted">No runs yet.</p>}
      {runs.data && runs.data.length > 0 && (
        <table className="grid">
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
                <td>{run.policy.name}</td>
                <td>{when(run.started_at ?? run.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <StartRun api={api} />
    </section>
  );
}
