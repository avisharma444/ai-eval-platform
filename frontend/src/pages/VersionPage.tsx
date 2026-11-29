// Review screen (R-04): a person approves or rejects each case by name, then publishes.
// The rules are enforced by the API; this page only makes them easy to follow.
//
// A decision names the content it covers: the case's content_sha256 as displayed. If the
// case changed since the page loaded, the API refuses (409) and records nothing; the page
// then reloads and shows what was reviewed beside the current content, and a new click is
// needed (ADR 0011).
import { useState } from "react";
import { ApiError, type Api } from "../api";
import { href } from "../router";
import type { Case, Json, Version } from "../types";
import { JsonBlock, Link, Loading, Problem, message, useLoad, when } from "../ui";

const REVIEWER_STORAGE = "eval-reviewer";

type Decision = "APPROVED" | "REJECTED";

function savedReviewer(): string {
  try {
    return sessionStorage.getItem(REVIEWER_STORAGE) ?? "";
  } catch {
    return "";
  }
}

/** Exactly what a decision covers: the fields the case digest is computed over. */
function content(c: Case): Json {
  return { input: c.input, expected: c.expected, metadata: c.metadata };
}

function CaseCard({ c, draft, busy, seen, onReview }: {
  c: Case; draft: boolean; busy: boolean; seen?: Case;
  onReview: (c: Case, decision: Decision, note: string) => void;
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
      {seen && (
        <div className="changed">
          <p className="small"><strong>Changed since you loaded it.</strong> Your decision was not recorded. Compare, then review the current content.</p>
          <div className="changed-columns">
            <section aria-label="What you reviewed">
              <h3>What you reviewed</h3>
              <JsonBlock value={content(seen)} />
            </section>
            <section aria-label="Current content">
              <h3>Current content</h3>
              <JsonBlock value={content(c)} />
            </section>
          </div>
        </div>
      )}
      {question ? <p className="question">{question}</p> : <JsonBlock value={c.input} />}
      {typeof exp.answerable === "boolean" ? (
        <p className="small">
          {exp.answerable ? <>Answerable from <strong>{docs.join(", ") || "—"}</strong></> : <strong>Not answerable: the application should refuse</strong>}
          {typeof exp.reference_answer === "string" && <> · expected: {exp.reference_answer}</>}
        </p>
      ) : (
        c.expected && <JsonBlock value={c.expected} />
      )}
      <details className="full-content">
        <summary>Full content</summary>
        <p className="small muted">A decision covers exactly this input, expected value and metadata, identified by <code className="hash">{c.content_sha256}</code>.</p>
        <JsonBlock value={content(c)} />
      </details>
      {draft && (
        <div className="review-actions">
          <input aria-label={`Note for ${c.case_key}`} placeholder="note (required to reject)" value={note}
                 onChange={(e) => setNote(e.target.value)} />
          <button type="button" disabled={busy} onClick={() => onReview(c, "APPROVED", note)}>Approve</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => onReview(c, "REJECTED", note)}>Reject</button>
        </div>
      )}
    </article>
  );
}

export function VersionPage({ api, versionId }: { api: Api; versionId: string }) {
  const path = `/versions/${encodeURIComponent(versionId)}`;
  const version = useLoad(() => api.get<Version>(path), [api, path]);
  const [reviewer, setReviewer] = useState(savedReviewer);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // case id -> the case as it was displayed when a refused decision was made
  const [stale, setStale] = useState<Record<string, Case>>({});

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

  /** Why a decision on `shown` was refused, judged from the version as it is now. */
  async function explainRefusal(shown: Case, err: ApiError): Promise<string> {
    const now = await api.get<Version>(path);
    const current = now.cases.find((x) => x.id === shown.id);
    if (now.status !== "DRAFT") return `Version ${now.number} was published meanwhile; your decision on ${shown.case_key} was not recorded.`;
    if (!current) return `${shown.case_key} was deleted meanwhile; your decision was not recorded.`;
    if (current.content_sha256 !== shown.content_sha256) {
      setStale((s) => ({ ...s, [shown.id]: shown }));
      return `${shown.case_key} changed after you loaded it; your decision was not recorded. Compare what you reviewed with the current content, then review it again.`;
    }
    return err.detail;
  }

  async function review(c: Case, decision: Decision, note: string) {
    if (!reviewer.trim()) return setProblem("Enter your name as reviewer before approving or rejecting.");
    if (decision === "REJECTED" && !note.trim()) return setProblem(`Add a note to ${c.case_key} saying why it is rejected.`);
    setProblem(null);
    setBusy(true);
    try {
      await api.post(`/cases/${encodeURIComponent(c.id)}/review`,
                     { reviewer: reviewer.trim(), decision, note: note.trim() || null, content_sha256: c.content_sha256 });
      setStale(({ [c.id]: _reviewed, ...rest }) => rest);
    } catch (err) {
      try {
        setProblem(err instanceof ApiError && (err.status === 409 || err.status === 404)
          ? await explainRefusal(c, err)
          : message(err));
      } catch (reloadErr) {
        setProblem(`${message(err)} (and reloading failed: ${message(reloadErr)})`);
      }
    } finally {
      setBusy(false);
      version.reload();
    }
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
      {v.cases.map((c) => (
        // also while reloading, so a card showing the old digest cannot be clicked
        <CaseCard key={c.id} c={c} draft={draft} busy={busy || version.loading} onReview={review}
                  seen={draft && stale[c.id]?.content_sha256 !== c.content_sha256 ? stale[c.id] : undefined} />
      ))}
    </section>
  );
}
