import { useEffect } from "react";
import type { Api } from "../api";
import { href } from "../router";
import type { Report, Warmup } from "../types";
import {
  JsonBlock, Link, Loading, Problem, StatusBadge, VerdictBadge, fmt, fmtInterval, shortId, useLoad, when,
} from "../ui";

function warmupText(w: Warmup): string {
  const attempts = w.attempts ?? 1;
  const tries = `${attempts} attempt${attempts === 1 ? "" : "s"}`;
  if (w.status_code !== null) return `HTTP ${w.status_code} after ${tries} in ${w.seconds} s`;
  return `failed (${w.error ?? "no reply"}) after ${tries} in ${w.seconds} s`;
}

function Banner({ report }: { report: Report }) {
  const { decision, run } = report;
  const running = run.status === "QUEUED" || run.status === "RUNNING";
  const label = decision ? (decision.status === "CERTIFIED" ? "CERTIFIED" : "NOT CERTIFIED") : running ? "RUNNING" : "NO DECISION";
  const tone = decision?.status === "CERTIFIED" ? "good" : running ? "pending" : "bad";
  return (
    <div className={`banner ${tone}`}>
      <div className="banner-main">
        <span className="verdict">{label}</span>
        <span className="exit">{run.exit_code === null ? "no exit code yet" : `exit code ${run.exit_code}`}</span>
      </div>
      {decision && decision.reasons.length > 0 && (
        <ul className="reasons">{decision.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
      {run.failure_reason && <p className="reasons">{run.failure_reason}</p>}
      {running && <p className="reasons">This page refreshes every few seconds until the run finishes.</p>}
    </div>
  );
}

export function RunReportPage({ api, runId }: { api: Api; runId: string }) {
  const report = useLoad(() => api.get<Report>(`/runs/${encodeURIComponent(runId)}/report`), [api, runId]);
  const status = report.data?.run.status;
  useEffect(() => {
    if (status !== "QUEUED" && status !== "RUNNING") return;
    const timer = setTimeout(report.reload, 3000);
    return () => clearTimeout(timer);
  }, [status, report]);

  if (report.loading && !report.data) return <Loading what="the report" />;
  if (report.error) return <Problem text={report.error} />;
  const r = report.data!;
  const run = r.run;
  return (
    <section>
      <p className="crumbs"><Link to={href.runs()}>Runs</Link> › run <code>{shortId(run.id)}</code></p>
      <h1>Run <code>{shortId(run.id)}</code> <StatusBadge status={run.status} /></h1>
      <Banner report={r} />

      <dl className="facts">
        <div><dt>Application</dt><dd>{run.application.name}</dd></div>
        <div><dt>Dataset</dt><dd><Link to={href.version(run.dataset.version_id)}>{run.dataset.name} v{run.dataset.number}</Link> <code className="hash">{run.dataset.checksum}</code></dd></div>
        <div><dt>Policy</dt><dd>{run.policy.name} v{run.policy.version} <code className="hash">{run.policy.checksum}</code></dd></div>
        <div><dt>Started · finished</dt><dd>{when(run.started_at)} · {when(run.finished_at)}</dd></div>
        {r.warmup && <div><dt>Warm-up</dt><dd>{warmupText(r.warmup)} <span className="muted">({r.warmup.url})</span></dd></div>}
      </dl>

      {r.decision && (
        <>
          <h2>Release gates</h2>
          <table className="grid">
            <thead><tr><th>Metric</th><th>Observed</th><th>95% interval</th><th>Threshold</th><th>Result</th><th>Flags</th><th>Reason</th></tr></thead>
            <tbody>
              {r.decision.gates.map((g) => (
                <tr key={g.metric}>
                  <td><code>{g.metric}</code></td>
                  <td>{fmt(g.observed)}</td>
                  <td>{fmtInterval(g.interval)}</td>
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
          </table>
        </>
      )}

      {r.complete && (
        <>
          <h2>Failing and errored results ({r.failures.length})</h2>
          {r.failures.length === 0 ? (
            <p className="muted">None: every applicable check passed.</p>
          ) : (
            <table className="grid">
              <thead><tr><th>Case</th><th>Check</th><th>Verdict</th><th>Cause</th></tr></thead>
              <tbody>
                {r.failures.map((f, i) => (
                  <tr key={`${f.case_key}-${f.check_id}-${i}`}>
                    <td>{f.case_key ? <Link to={href.case(run.id, f.case_key)}><code>{f.case_key}</code> → evidence</Link> : <span className="muted">whole run</span>}</td>
                    <td><code>{f.check_id}</code></td>
                    <td><VerdictBadge verdict={f.verdict} /></td>
                    <td className="small">{f.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="muted small">
            All results: {r.verdict_counts.PASS} pass · {r.verdict_counts.FAIL} fail · {r.verdict_counts.NOT_APPLICABLE} not applicable (never scored) · {r.verdict_counts.ERROR} error (counted as failures)
          </p>

          <h2>Metrics</h2>
          <table className="grid">
            <thead><tr><th>Metric</th><th>Value</th><th>95% interval</th><th>n</th><th>Pass</th><th>Fail</th><th>N/A</th><th>Error</th><th>Notes</th></tr></thead>
            <tbody>
              {r.metrics.map((m) => (
                <tr key={m.metric_id}>
                  <td><code>{m.metric_id}</code></td>
                  <td>{fmt(m.value)}</td>
                  <td>{fmtInterval(m.interval)}</td>
                  <td>{m.n}</td>
                  <td>{m.counts.PASS ?? "—"}</td>
                  <td>{m.counts.FAIL ?? "—"}</td>
                  <td>{m.counts.NOT_APPLICABLE ?? "—"}</td>
                  <td>{m.counts.ERROR ?? "—"}</td>
                  <td className="small">
                    {m.low_confidence && <span className="badge warn">low confidence</span>} {m.notes.join("; ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">Latency is measured by the evaluator around each call and reported as p50 and p95, never as a mean.</p>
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
