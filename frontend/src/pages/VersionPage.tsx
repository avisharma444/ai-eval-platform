// Review screen (R-04): a person approves or rejects each case by name, then publishes.
// The rules are enforced by the API; this page only makes them easy to follow.
import { useState } from "react";
import type { Api } from "../api";
import { href } from "../router";
import type { Case, Json, Version } from "../types";
import { JsonBlock, Link, Loading, Problem, message, useLoad, when } from "../ui";

const REVIEWER_STORAGE = "eval-reviewer";

function savedReviewer(): string {
  try {
    return sessionStorage.getItem(REVIEWER_STORAGE) ?? "";
  } catch {
    return "";
  }
}

function CaseCard({ c, draft, onReview }: {
  c: Case; draft: boolean; onReview: (c: Case, decision: "APPROVED" | "REJECTED", note: string) => void;
}) {
  const [note, setNote] = useState("");
  const question = typeof c.input.question === "string" ? c.input.question : null;
  const exp = (c.expected ?? {}) as Json;
  const docs = Array.isArray(exp.relevant_doc_ids) ? (exp.relevant_doc_ids as string[]) : [];
  return (
    <article className={`case review-${c.review.status.toLowerCase()}`}>
      <header>
        <code>{c.case_key}</code>
        <span className={`badge ${c.review.status === "APPROVED" ? "good" : c.review.status === "REJECTED" ? "bad" : "pending-badge"}`}>
          {c.review.status}
        </span>
        {c.review.by && <span className="muted small">by {c.review.by}{c.review.note ? `: ${c.review.note}` : ""}</span>}
        <span className="muted small right">{c.origin}{c.generator ? ` · ${String((c.generator as Json).model)}` : ""}</span>
      </header>
      {question ? <p className="question">{question}</p> : <JsonBlock value={c.input} />}
      {typeof exp.answerable === "boolean" ? (
        <p className="small">
          {exp.answerable ? <>Answerable from <strong>{docs.join(", ") || "—"}</strong></> : <strong>Not answerable: the application should refuse</strong>}
          {typeof exp.reference_answer === "string" && <> · expected: {exp.reference_answer}</>}
        </p>
      ) : (
        c.expected && <JsonBlock value={c.expected} />
      )}
      {draft && (
        <div className="review-actions">
          <input aria-label={`Note for ${c.case_key}`} placeholder="note (required to reject)" value={note}
                 onChange={(e) => setNote(e.target.value)} />
          <button type="button" onClick={() => onReview(c, "APPROVED", note)}>Approve</button>
          <button type="button" className="secondary" onClick={() => onReview(c, "REJECTED", note)}>Reject</button>
        </div>
      )}
    </article>
  );
}

export function VersionPage({ api, versionId }: { api: Api; versionId: string }) {
  const version = useLoad(() => api.get<Version>(`/versions/${encodeURIComponent(versionId)}`), [api, versionId]);
  const [reviewer, setReviewer] = useState(savedReviewer);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function rememberReviewer(name: string) {
    setReviewer(name);
    try {
      sessionStorage.setItem(REVIEWER_STORAGE, name);
    } catch {
      // not essential
    }
  }

  async function act(action: () => Promise<unknown>) {
    setProblem(null);
    setBusy(true);
    try {
      await action();
      version.reload();
    } catch (err) {
      setProblem(message(err));
    } finally {
      setBusy(false);
    }
  }

  function review(c: Case, decision: "APPROVED" | "REJECTED", note: string) {
    if (!reviewer.trim()) return setProblem("Enter your name as reviewer before approving or rejecting.");
    if (decision === "REJECTED" && !note.trim()) return setProblem(`Add a note to ${c.case_key} saying why it is rejected.`);
    void act(() => api.post(`/cases/${encodeURIComponent(c.id)}/review`,
                            { reviewer: reviewer.trim(), decision, note: note.trim() || null }));
  }

  if (version.loading && !version.data) return <Loading what="the version" />;
  if (version.error) return <Problem text={version.error} />;
  const v = version.data!;
  const draft = v.status === "DRAFT";
  const notApproved = v.cases.filter((c) => c.review.status !== "APPROVED").length;
  return (
    <section>
      <p className="crumbs"><Link to={href.datasets()}>Datasets</Link> › version {v.number}</p>
      <h1>Version {v.number} <span className={`badge ${draft ? "pending-badge" : "good"}`}>{v.status}</span></h1>
      {draft ? (
        <div className="panel review-bar">
          <label htmlFor="reviewer">Reviewer name</label>
          <input id="reviewer" value={reviewer} onChange={(e) => rememberReviewer(e.target.value)} placeholder="recorded with every decision" />
          <span className="small">{v.unreviewed} of {v.case_count} cases still need review</span>
          <button type="button" disabled={busy || v.unreviewed > 0} onClick={() => {
            if (!reviewer.trim()) return setProblem("Enter your name as reviewer before publishing.");
            void act(() => api.post(`/versions/${encodeURIComponent(v.id)}/publish`, { publisher: reviewer.trim() }));
          }}>
            Publish version {v.number}
          </button>
          {notApproved > 0 && v.unreviewed === 0 && <span className="small">Rejected cases must be edited or removed before publishing.</span>}
        </div>
      ) : (
        <div className="panel">
          <p>Frozen: published by {v.published_by} on {when(v.published_at)}.</p>
          <p className="small">Checksum <code className="hash">{v.checksum}</code> covers the content of every case; runs verify it before calling the application.</p>
        </div>
      )}
      <Problem text={problem} />
      {v.cases.map((c) => <CaseCard key={c.id} c={c} draft={draft} onReview={review} />)}
    </section>
  );
}
