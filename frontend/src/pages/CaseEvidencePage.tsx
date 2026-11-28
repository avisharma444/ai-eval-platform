// The second click: everything about one case in one run. What was asked and expected,
// what each check concluded, and exactly what the application returned.
import type { Api } from "../api";
import { href } from "../router";
import type { Case, CheckResult, Json, Observation, Report, Version } from "../types";
import { JsonBlock, Link, Loading, Problem, VerdictBadge, fmt, shortId, useLoad } from "../ui";

interface Context { chunk_id?: string; doc_id?: string; title?: string; heading?: string; text?: string; score?: number }

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function Expected({ c }: { c: Case | undefined }) {
  if (!c) return <p className="muted">The test case is not available.</p>;
  const question = text(c.input.question);
  const exp = (c.expected ?? {}) as Json;
  const docs = Array.isArray(exp.relevant_doc_ids) ? (exp.relevant_doc_ids as string[]) : null;
  return (
    <div className="panel">
      <h2>The case</h2>
      {question ? <p className="question">{question}</p> : <JsonBlock value={c.input} />}
      <dl className="facts">
        {typeof exp.answerable === "boolean" && (
          <div><dt>Answerable from the documents</dt><dd>{exp.answerable ? "yes" : "no: the application should refuse"}</dd></div>
        )}
        {docs && docs.length > 0 && <div><dt>Documents that hold the answer</dt><dd>{docs.join(", ")}</dd></div>}
        {text(exp.reference_answer) && <div><dt>Reference answer (for people; not scored)</dt><dd>{text(exp.reference_answer)}</dd></div>}
        <div><dt>Review</dt><dd>{c.review.status}{c.review.by ? ` by ${c.review.by}` : ""}</dd></div>
      </dl>
      {!question && !docs && <JsonBlock value={c.expected} />}
    </div>
  );
}

function Returned({ o }: { o: Observation }) {
  const payload = o.payload ?? {};
  const answer = text(payload.answer);
  const contexts = Array.isArray(payload.contexts) ? (payload.contexts as Context[]) : null;
  return (
    <div className="panel">
      <h2>What the application returned</h2>
      {o.error ? (
        <p className="problem">The call failed: {o.error}</p>
      ) : (
        <>
          {answer !== null && <blockquote className="answer">{answer}</blockquote>}
          <dl className="facts">
            {typeof payload.refused === "boolean" && <div><dt>Refused</dt><dd>{payload.refused ? "yes" : "no"}</dd></div>}
            <div><dt>Latency (measured by the evaluator)</dt><dd>{o.latency_ms === null ? "—" : `${o.latency_ms.toFixed(0)} ms`}</dd></div>
          </dl>
          {contexts && (
            <>
              <h3>Retrieved, in rank order</h3>
              <table className="grid">
                <thead><tr><th>#</th><th>Document</th><th>Chunk</th><th>Score</th><th>Text</th></tr></thead>
                <tbody>
                  {contexts.map((ctx, i) => (
                    <tr key={ctx.chunk_id ?? i}>
                      <td>{i + 1}</td>
                      <td>{ctx.title ?? ctx.doc_id}</td>
                      <td><code>{ctx.chunk_id}</code></td>
                      <td>{fmt(ctx.score)}</td>
                      <td className="small">{ctx.text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
      <details>
        <summary>Raw observation (exactly as stored)</summary>
        <JsonBlock value={o} />
      </details>
    </div>
  );
}

export function CaseEvidencePage({ api, runId, caseKey }: { api: Api; runId: string; caseKey: string }) {
  const id = encodeURIComponent(runId);
  const key = encodeURIComponent(caseKey);
  const loaded = useLoad(async () => {
    const [report, observation, results] = await Promise.all([
      api.get<Report>(`/runs/${id}/report`),
      api.get<Observation>(`/runs/${id}/observations/${key}`),
      api.get<CheckResult[]>(`/runs/${id}/results?case_key=${key}`),
    ]);
    const version = await api.get<Version>(`/versions/${encodeURIComponent(report.run.dataset.version_id)}`);
    return { report, observation, results, testCase: version.cases.find((c) => c.case_key === caseKey) };
  }, [api, runId, caseKey]);

  if (loaded.loading) return <Loading what="the evidence" />;
  if (loaded.error) return <Problem text={loaded.error} />;
  const { observation, results, testCase } = loaded.data!;
  return (
    <section>
      <p className="crumbs">
        <Link to={href.runs()}>Runs</Link> › <Link to={href.run(runId)}>run <code>{shortId(runId)}</code></Link> › case <code>{caseKey}</code>
      </p>
      <h1>Case <code>{caseKey}</code></h1>
      <Expected c={testCase} />
      <div className="panel">
        <h2>What the checks concluded</h2>
        <table className="grid">
          <thead><tr><th>Check</th><th>Verdict</th><th>Score</th><th>Reason</th><th>Evidence</th></tr></thead>
          <tbody>
            {results.map((res) => (
              <tr key={res.check_id}>
                <td><code>{res.check_id}</code></td>
                <td><VerdictBadge verdict={res.verdict} /></td>
                <td>{fmt(res.score)}</td>
                <td className="small">{res.reason}</td>
                <td className="small">
                  {Object.keys(res.evidence ?? {}).length === 0 ? "—" : (
                    <details>
                      <summary>{Object.keys(res.evidence).join(", ")}</summary>
                      <JsonBlock value={res.evidence} />
                    </details>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Returned o={observation} />
    </section>
  );
}
