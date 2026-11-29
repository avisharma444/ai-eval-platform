import { useEffect, useState } from "react";
import type { Api } from "../api";
import { href } from "../router";
import type { CheckResult, Report, Warmup } from "../types";
import {
  CheckEvidence, DataTable, IntervalValue, JsonBlock, Link, Loading, Problem, StatusBadge, VerdictBadge,
  fmt, shortId, useLoad, when,
} from "../ui";

const metricLabels: Readonly<Record<string, string>> = {
  context_precision_at_k: "Document-label precision among returned chunks",
  context_recall: "Document recall at k",
  mrr: "MRR at k by document label",
  refusal_correctness: "Pooled refusal correctness (answerable + unanswerable)",
  refusal_on_answerable: "Non-refusal rate on answerable questions",
  refusal_on_unanswerable: "Refusal rate on unanswerable questions",
  goal_completion: "Conversation goal completion rate",
  over_refusal: "Mean in-scope refusal rate per conversation",
  under_refusal: "Mean out-of-scope answer rate per conversation",
  ttft_p50_ms: "p50 time to first visible token across turns",
  ttft_p95_ms: "p95 time to first visible token across turns",
  accuracy_bootstrap: "Test-set accuracy with a bootstrap interval",
  auc: "Area under the ROC curve",
  f1: "F1 for the positive class",
  brier_score: "Mean squared probability error",
  selection_rate_ratio: "Lowest group selection rate divided by highest",
  equal_opportunity_gap: "Largest difference in group true positive rates",
  psi: "Population Stability Index against validation scores",
  latency_p50_ms: "p50 of successful calls, after the warm-up",
  latency_p95_ms: "p95 of successful calls, after the warm-up",
};

function MetricLabel({ id }: { id: string }) {
  const label = Object.prototype.hasOwnProperty.call(metricLabels, id) ? metricLabels[id] : null;
  return <><code>{id}</code>{label && <span className="muted small block">{label}</span>}</>;
}

function revision(value: string | null | undefined) {
  if (value === undefined) return "Not recorded";
  return value === null ? "Not reported" : <code>{value}</code>;
}

function warmupText(w: Warmup): string {
  const attempts = w.attempts ?? 1;
  const tries = `${attempts} attempt${attempts === 1 ? "" : "s"}`;
  if (w.status_code !== null) return `HTTP ${w.status_code} after ${tries} in ${w.seconds} s`;
  return `failed (${w.error ?? "no reply"}) after ${tries} in ${w.seconds} s`;
}

function Banner({ report, refreshFailed }: { report: Report; refreshFailed: boolean }) {
  const { decision, run } = report;
  const running = run.status === "QUEUED" || run.status === "RUNNING";
  const label = decision ? (decision.status === "CERTIFIED" ? "CERTIFIED" : "NOT CERTIFIED") : running ? run.status : "NO DECISION";
  const tone = decision?.status === "CERTIFIED" ? "good" : running ? "pending" : "bad";
  return (
    <div className={`banner ${tone}`} aria-live="polite">
      <div className="banner-main">
        <span className="verdict">{label}</span>
        <span className="exit">{run.exit_code === null ? "no exit code yet" : `exit code ${run.exit_code}`}</span>
      </div>
      {decision && decision.reasons.length > 0 && (
        <ul className="reasons">{decision.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
      {run.failure_reason && <p className="reasons">{run.failure_reason}</p>}
      {running && !refreshFailed && <p className="reasons">This page refreshes every few seconds until the run finishes.</p>}
    </div>
  );
}

function RunChecks({ api, runId }: { api: Api; runId: string }) {
  const checks = useLoad(async () => {
    const results = await api.get<CheckResult[]>(`/runs/${encodeURIComponent(runId)}/results`);
    return results.filter((result) => result.case_key === null);
  }, [api, runId]);
  return (
    <>
      {checks.loading && <Loading what="run-level checks" />}
      <Problem text={checks.error} retry={checks.reload} />
      {checks.data?.length === 0 && <p className="muted">This run has no run-level checks.</p>}
      {checks.data?.map((result) => (
        <article key={result.check_id} className="panel">
          <h3><code>{result.check_id}</code> <VerdictBadge verdict={result.verdict} /></h3>
          <p>{result.reason}</p>
          {result.score !== null && <p>Score {fmt(result.score)}</p>}
          {result.interval && <IntervalValue interval={result.interval} />}
          <CheckEvidence result={result} />
        </article>
      ))}
    </>
  );
}

function RunChecksDisclosure({ api, runId }: { api: Api; runId: string }) {
  const [requested, setRequested] = useState(false);
  return (
    <details onToggle={(event) => { if (event.currentTarget.open) setRequested(true); }}>
      <summary>Run-level checks</summary>
      {requested && <RunChecks api={api} runId={runId} />}
    </details>
  );
}

export function RunReportPage({ api, runId }: { api: Api; runId: string }) {
  const report = useLoad(() => api.get<Report>(`/runs/${encodeURIComponent(runId)}/report`), [api, runId]);
  const status = report.data?.run.status;
  const { error, loading, reload } = report;
  useEffect(() => {
    if (error || loading || (status !== "QUEUED" && status !== "RUNNING")) return;
    const timer = setTimeout(reload, 3000);
    return () => clearTimeout(timer);
  }, [status, error, loading, reload]);

  if (!report.data) return (
    <section>
      <p className="crumbs"><Link to={href.runs()}>Runs</Link></p>
      {loading ? <Loading what="the report" /> : <Problem text={error} retry={reload} />}
    </section>
  );
  const r = report.data;
  const run = r.run;
  const gateIds = new Set(r.decision?.gates.map((gate) => gate.metric));
  return (
    <section>
      <p className="crumbs"><Link to={href.runs()}>Runs</Link> › run <code>{shortId(run.id)}</code></p>
      <h1>Run <code>{shortId(run.id)}</code> <StatusBadge status={run.status} /></h1>
      <Banner report={r} refreshFailed={error !== null} />
      <Problem text={error && `Could not refresh the run: ${error}`} retry={reload} />

      <section className="panel" aria-labelledby="certification-coverage">
        <h2 id="certification-coverage">What this certification covers</h2>
        <dl className="facts">
          <div><dt>Frozen policy</dt><dd><span>{run.policy.name} v{run.policy.version}</span> <code className="hash">{run.policy.checksum}</code></dd></div>
          <div><dt>Dataset evaluated in this run</dt><dd><Link to={href.version(run.dataset.version_id)}>{run.dataset.name} v{run.dataset.number}</Link> <code className="hash">{run.dataset.checksum}</code></dd></div>
        </dl>
        <p>{run.policy.scope ?? "Not stated (this policy predates scope statements)"}</p>
      </section>

      <dl className="facts">
        <div><dt>Application</dt><dd>{run.application.name}</dd></div>
        <div><dt>Started · finished</dt><dd>{when(run.started_at)} · {when(run.finished_at)}</dd></div>
        {r.warmup && <div><dt>Warm-up</dt><dd>{warmupText(r.warmup)} <span className="muted">({r.warmup.url})</span></dd></div>}
        {r.manifest && <>
          <div><dt>Evaluator revision</dt><dd>{revision(r.manifest.evaluator_revision)}</dd></div>
          <div><dt>Target revision (from warm-up)</dt><dd>{revision(r.manifest.target_revision)}</dd></div>
          {r.manifest.core_version && <div><dt>Core version</dt><dd><code>{r.manifest.core_version}</code></dd></div>}
        </>}
      </dl>

      {r.decision && (
        <>
          <h2>Release gates</h2>
          <DataTable label="Release gates">
            <thead><tr><th>Metric</th><th>Observed</th><th>Confidence interval</th><th>Threshold</th><th>Result</th><th>Flags</th><th>Reason</th></tr></thead>
            <tbody>
              {r.decision.gates.map((g) => (
                <tr key={g.metric}>
                  <td><MetricLabel id={g.metric} /></td>
                  <td>{fmt(g.observed)}</td>
                  <td><IntervalValue interval={g.interval} /></td>
                  <td>{g.threshold}</td>
                  <td><span className={`badge ${g.status === "PASS" ? "good" : "bad"}`}>{g.status === "INSUFFICIENT_EVIDENCE" ? "INSUFFICIENT EVIDENCE" : g.status}</span></td>
                  <td>
                    {g.borderline && <span className="badge warn">borderline</span>}
                    {g.low_confidence && <span className="badge warn">low confidence</span>}
                  </td>
                  <td className="small">{g.reason}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </>
      )}

      {r.complete && (
        <>
          <h2>Failing and errored results ({r.failures.length})</h2>
          {r.failures.length === 0 ? (
            <p className="muted">None: every applicable check passed.</p>
          ) : (
            <DataTable label="Failing and errored results">
              <thead><tr><th>Case</th><th>Check</th><th>Verdict</th><th>Cause</th></tr></thead>
              <tbody>
                {r.failures.map((f, i) => (
                  <tr key={`${f.case_key}-${f.check_id}-${i}`}>
                    <td>{f.case_key !== null
                      ? <Link to={href.case(run.id, f.case_key)}><code>{f.case_key}</code> → evidence</Link>
                      : <details className="inline-evidence">
                          <summary>Run evidence for {f.check_id}</summary>
                          <CheckEvidence result={f} />
                        </details>}</td>
                    <td><code>{f.check_id}</code></td>
                    <td><VerdictBadge verdict={f.verdict} /></td>
                    <td className="small">{f.reason}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
          <p className="muted small">
            All results: {r.verdict_counts.PASS} pass · {r.verdict_counts.FAIL} fail · {r.verdict_counts.NOT_APPLICABLE} not applicable (never scored) · {r.verdict_counts.ERROR} error (counted as failures)
          </p>

          <h2>Metrics</h2>
          <DataTable label="Metrics">
            <thead><tr><th>Metric</th><th>Value</th><th>Confidence interval</th><th>n</th><th>Pass</th><th>Fail</th><th>N/A</th><th>Error</th><th>Notes</th></tr></thead>
            <tbody>
              {r.metrics.map((m) => (
                <tr key={m.metric_id}>
                  <td><MetricLabel id={m.metric_id} /></td>
                  <td>{m.status === "INSUFFICIENT_EVIDENCE" ? "Insufficient evidence" : fmt(m.value)}</td>
                  <td><IntervalValue interval={m.interval} /></td>
                  <td>{m.n}</td>
                  <td>{m.counts.PASS ?? "—"}</td>
                  <td>{m.counts.FAIL ?? "—"}</td>
                  <td>{m.counts.NOT_APPLICABLE ?? "—"}</td>
                  <td>{m.counts.ERROR ?? "—"}</td>
                  <td className="small">
                    {(m.metric_id === "refusal_on_answerable" || m.metric_id === "refusal_on_unanswerable")
                      && !gateIds.has(m.metric_id) && <span className="badge muted-badge">Ungated</span>}
                    {m.low_confidence && <span className="badge warn">low confidence</span>} {m.notes.join("; ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <RunChecksDisclosure key={run.id} api={api} runId={run.id} />
        </>
      )}

      {r.manifest && (
        <details>
          <summary>Run manifest (what exactly was evaluated)</summary>
          <JsonBlock value={r.manifest} />
        </details>
      )}
    </section>
  );
}
