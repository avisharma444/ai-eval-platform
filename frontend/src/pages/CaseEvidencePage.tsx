// The second click: everything about one case in one run. What was asked and expected,
// what each check concluded, and exactly what the application returned.
import type { Api } from "../api";
import { href } from "../router";
import type { Case, CheckResult, Observation, Report, Version } from "../types";
import { CheckEvidence, DataTable, JsonBlock, Link, Loading, Problem, VerdictBadge, fmt, isJsonObject, shortId, useLoad } from "../ui";

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function Expected({ c, docs }: { c: Case | undefined; docs: string[] | null }) {
  if (!c) return <p className="muted">The test case is not available.</p>;
  const question = text(c.input.question);
  const exp = c.expected ?? {};
  return (
    <div className="panel">
      <h2>The case</h2>
      {question ? <p className="question">{question}</p> : <JsonBlock value={c.input} />}
      <dl className="facts">
        {typeof exp.answerable === "boolean" && (
          <div><dt>Answerable from the documents</dt><dd>{exp.answerable ? "yes" : "no: the application should refuse"}</dd></div>
        )}
        {docs && docs.length > 0 && <div><dt>Labelled documents</dt><dd>{docs.join(", ")}</dd></div>}
        {text(exp.reference_answer) && <div><dt>Reference answer for reviewers (unscored)</dt><dd>{text(exp.reference_answer)}</dd></div>}
        <div><dt>Review</dt><dd>{c.review.status}{c.review.by ? ` by ${c.review.by}` : ""}</dd></div>
        {c.content_sha256 && <div><dt>Reviewed case revision</dt><dd><code className="hash">{c.content_sha256}</code></dd></div>}
      </dl>
      <details>
        <summary>Full case content</summary>
        <JsonBlock value={{ input: c.input, expected: c.expected, metadata: c.metadata }} />
      </details>
    </div>
  );
}

function Returned({ o, docs }: { o: Observation; docs: string[] | null }) {
  const payload = isJsonObject(o.payload) ? o.payload : {};
  const answer = text(payload.answer);
  const contexts = Array.isArray(payload.contexts) && payload.contexts.every(isJsonObject) ? payload.contexts : null;
  const turns = Array.isArray(payload.turns) && payload.turns.every(isJsonObject) ? payload.turns : null;
  const labelChunks = docs !== null && docs.length > 0;
  return (
    <div className="panel">
      <h2>What the application returned</h2>
      {o.error ? (
        <p className="problem">The call failed: {o.error}</p>
      ) : (
        <>
          {answer !== null && <blockquote className="answer">{answer}</blockquote>}
          <dl className="facts">
            {typeof payload.refused === "boolean" && <div><dt>Refusal flag returned by the application</dt><dd>{payload.refused ? "yes" : "no"}</dd></div>}
            {typeof payload.score === "number" && <div><dt>Predicted probability of label 1</dt><dd>{fmt(payload.score)}</dd></div>}
            {text(payload.model_id) && <div><dt>Model</dt><dd>{text(payload.model_id)}</dd></div>}
            {text(payload.model_version) && <div><dt>Model version</dt><dd><code>{text(payload.model_version)}</code></dd></div>}
            <div><dt>Latency (measured by the evaluator)</dt><dd>{o.latency_ms === null ? "—" : `${o.latency_ms.toFixed(0)} ms`}</dd></div>
          </dl>
          {turns && (
            <>
              <h3>Conversation transcript</h3>
              <ol>
                {turns.map((turn, index) => (
                  <li key={index}>
                    <p><strong>User</strong> {text(turn.user)}</p>
                    {text(turn.assistant) && <blockquote className="answer">{text(turn.assistant)}</blockquote>}
                    {text(turn.refusal) && turn.refusal !== turn.assistant && <p>{text(turn.refusal)}</p>}
                    {typeof turn.ttft_ms === "number" && <p className="muted small">{turn.ttft_ms.toFixed(0)} ms to first token</p>}
                  </li>
                ))}
              </ol>
            </>
          )}
          {contexts && (
            <>
              <h3>Retrieved, in rank order</h3>
              {labelChunks && <p className="muted small">Document labels identify the source document. Passage support for the answer is outside the retrieval checks.</p>}
              {contexts.length === 0 ? <p className="muted">The application returned no chunks.</p> : (
              <DataTable label="Ranked chunks">
                <thead><tr><th>Rank</th><th>Document</th><th>Chunk</th><th>Retrieval score</th><th>Text</th></tr></thead>
                <tbody>
                  {contexts.map((ctx, i) => {
                    const docId = text(ctx.doc_id);
                    const title = text(ctx.title);
                    return (
                    <tr key={i}>
                      <td>{i + 1}</td>
                      <td>{title ?? docId}
                        {title && docId && <code className="muted small block">{docId}</code>}
                        {labelChunks && docId && <span className="muted small block">
                          {docs.includes(docId) ? "From a labelled document" : "Document outside the labels"}
                        </span>}
                      </td>
                      <td><code>{text(ctx.chunk_id)}</code></td>
                      <td>{fmt(typeof ctx.score === "number" ? ctx.score : null)}</td>
                      <td className="small">{text(ctx.text)}</td>
                    </tr>
                    );
                  })}
                </tbody>
              </DataTable>
              )}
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
    const [observation, results] = await Promise.all([
      api.get<Observation>(`/runs/${id}/observations/${key}`),
      api.get<CheckResult[]>(`/runs/${id}/results?case_key=${key}`),
    ]);
    return { observation, results };
  }, [api, id, key]);
  const testCase = useLoad(async () => {
    const report = await api.get<Report>(`/runs/${id}/report`);
    const version = await api.get<Version>(`/versions/${encodeURIComponent(report.run.dataset.version_id)}`);
    return version.cases.find((c) => c.case_key === caseKey);
  }, [api, id, caseKey]);

  const crumbs = <p className="crumbs">
    <Link to={href.runs()}>Runs</Link> › <Link to={href.run(runId)}>run <code>{shortId(runId)}</code></Link> › case <code>{caseKey}</code>
  </p>;
  if (!loaded.data || loaded.error) return (
    <section>
      {crumbs}
      {loaded.loading ? <Loading what="the evidence" /> : <Problem text={loaded.error} retry={loaded.reload} />}
    </section>
  );
  const { observation, results } = loaded.data;
  const docLabels = testCase.data?.expected?.relevant_doc_ids;
  const docs = Array.isArray(docLabels) ? docLabels.filter((id): id is string => typeof id === "string") : null;
  return (
    <section>
      {crumbs}
      <h1>Case <code>{caseKey}</code></h1>
      {testCase.loading ? <Loading what="the test case" />
        : testCase.error ? <Problem text={`Could not load the test case: ${testCase.error}`} retry={testCase.reload} />
        : <Expected c={testCase.data ?? undefined} docs={docs} />}
      <div className="panel">
        <h2>What the checks concluded</h2>
        <DataTable label="Case checks">
          <thead><tr><th>Check</th><th>Verdict</th><th>Score</th><th>Reason</th><th>Evidence</th></tr></thead>
          <tbody>
            {results.map((res) => (
              <tr key={res.check_id}>
                <td><code>{res.check_id}</code></td>
                <td><VerdictBadge verdict={res.verdict} /></td>
                <td>{fmt(res.score)}</td>
                <td className="small">{res.reason}</td>
                <td className="small">
                  <details className="inline-evidence" open={res.verdict === "FAIL" || res.verdict === "ERROR"}>
                    <summary>Evidence for {res.check_id}</summary>
                    <CheckEvidence result={res} />
                  </details>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      </div>
      <Returned o={observation} docs={docs} />
    </section>
  );
}
